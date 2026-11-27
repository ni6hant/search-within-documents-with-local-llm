"""Local PDF Intelligence HTTP API (loopback only by default)."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .answer_service import AnswerService
from .chunker import Chunker
from .config import Settings
from .database import Database
from .document_processor import DocumentProcessor
from .embeddings import EmbeddingService
from .llm_client import LLMClient
from .pdf_extractor import PDFExtractor
from .retrieval import RetrievalService
from .upload import stream_uploads
from .worker import IndexingWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("pdf-intel")

settings = Settings()
settings.ensure_directories()

db = Database(settings.db_path)
embedder = EmbeddingService(
    model_name=settings.embedding_model_name,
    dimensions=settings.embedding_dimensions,
    batch_size=settings.embedding_batch_size,
    device=settings.embedding_device,
)
processor = DocumentProcessor(
    db, PDFExtractor(), Chunker(settings.chunk_size_chars, settings.chunk_overlap_chars),
    embedder, settings,
)
retriever = RetrievalService(db, embedder, settings.retrieval_top_k, settings.context_budget_chars)
llm = LLMClient(
    base_url=settings.lm_studio_base_url,
    model_id=settings.lm_studio_model_id,
    timeout_seconds=settings.lm_studio_timeout_seconds,
    max_tokens=settings.lm_studio_max_tokens,
    temperature=settings.lm_studio_temperature,
)
answer_service = AnswerService(llm, settings.context_budget_chars)
worker = IndexingWorker(db, processor, settings.index_worker_count)


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker.start()
    logger.info("Backend ready at %s:%s", settings.bind_address, settings.bind_port)
    yield
    worker.stop()


app = FastAPI(title="Local PDF Intelligence", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    question: str
    document_ids: list[int] | None = None


class ChatCreate(BaseModel):
    title: str = "New chat"


@app.get("/")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "local-pdf-intelligence"}


@app.get("/api/status")
def status() -> dict[str, Any]:
    lm = llm.health_check()
    return {
        "backend": "running",
        "database": str(db.db_path),
        "documents_ready": len(db.list_ready_documents()),
        "pending_jobs": worker.pending(),
        "llm": lm,
        "lm_studio": lm,
        "active_llm": llm.active(),
        "embedding": {
            "model": embedder.model_name,
            "device": embedder.device,
            "available": embedder.is_available,
            "neural": embedder.is_neural,
        },
        "config": {
            "upload_limit_bytes": settings.upload_max_file_size_bytes,
            "index_workers": settings.index_worker_count,
            "chunk_size_chars": settings.chunk_size_chars,
            "retrieval_top_k": settings.retrieval_top_k,
            "context_budget_chars": settings.context_budget_chars,
        },
    }


@app.get("/api/llm/providers")
def llm_providers() -> dict[str, Any]:
    return {"providers": LLMClient.detect_providers()}


@app.get("/api/llm/active")
def llm_active() -> dict[str, Any]:
    return {"active": llm.active(), "health": llm.health_check()}


class LLMSelect(BaseModel):
    provider: str
    model: str


@app.post("/api/llm/active")
def llm_select(payload: LLMSelect) -> dict[str, Any]:
    providers = LLMClient.detect_providers()
    match = next((p for p in providers if p["provider"] == payload.provider), None)
    if not match or not match["connected"]:
        raise HTTPException(status_code=400, detail=f"Provider {payload.provider} is not reachable")
    if payload.model not in match["models"]:
        raise HTTPException(status_code=400, detail=f"Model {payload.model} is not served by {payload.provider}")
    llm.set_active(payload.provider, payload.model, match["base_url"])
    return {"active": llm.active(), "health": llm.health_check()}


@app.post("/documents")
async def upload_documents(request: Request) -> dict[str, Any]:
    try:
        uploads = await stream_uploads(request, max_files=50)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not uploads:
        raise HTTPException(status_code=400, detail="No files were provided")

    results: list[dict[str, Any]] = []
    for filename, path in uploads:
        try:
            suffix = Path(filename).suffix.lower()
            if suffix != ".pdf":
                results.append({
                    "status": "Failed", "original_name": filename,
                    "error": "Only PDF files are supported",
                })
                continue
            result = processor.prepare(path, filename)
            if result["status"] == "Processing":
                worker.submit(int(result["document_id"]))
            results.append(result)
        except Exception as exc:
            logger.exception("Upload failed for %s", filename)
            results.append({
                "status": "Failed", "original_name": filename,
                "error": f"Upload error: {type(exc).__name__}",
            })
        finally:
            if path.exists():
                path.unlink(missing_ok=True)

    return {
        "results": results,
        "processing": sum(1 for r in results if r["status"] == "Processing"),
        "failed": sum(1 for r in results if r["status"] == "Failed"),
    }


@app.get("/documents")
def list_documents() -> dict[str, Any]:
    documents = db.list_documents()
    return {
        "documents": documents,
        "ready_count": sum(1 for d in documents if d["status"] == "Ready"),
    }


@app.get("/documents/{document_id}")
def get_document(document_id: int) -> dict[str, Any]:
    doc = db.get_document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"document": doc, "pages": db.list_pages(document_id)}


@app.delete("/documents/{document_id}")
def delete_document(document_id: int) -> dict[str, Any]:
    doc = db.get_document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    db.mark_document_unavailable(document_id)
    for job in db.list_jobs():
        if job["document_id"] == document_id and job["state"] in ("Queued", "Processing"):
            db.update_job(job["id"], "Cancelled", "Deleted by user")
    db.delete_document(document_id)
    stored = Path(doc["stored_path"])
    if stored.exists():
        try:
            stored.unlink()
        except OSError as exc:
            logger.warning("Could not remove stored PDF: %s", type(exc).__name__)
    return {"deleted": document_id}


def _public_chunk(chunk: dict[str, Any]) -> dict[str, Any]:
    safe = dict(chunk)
    safe["has_embedding"] = bool(safe.pop("embedding", None))
    return safe


@app.get("/documents/{document_id}/chunks")
def list_document_chunks(document_id: int) -> dict[str, Any]:
    return {"chunks": [_public_chunk(c) for c in db.list_chunks([document_id])]}


@app.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: int) -> dict[str, Any]:
    chunk = db.get_chunk(chunk_id)
    if not chunk:
        raise HTTPException(status_code=404, detail="Chunk not found")
    return {"chunk": _public_chunk(chunk)}


@app.post("/chats")
def create_chat(payload: ChatCreate = Body(default_factory=ChatCreate)) -> dict[str, Any]:
    chat_id = db.create_chat(payload.title)
    return {"chat": db.get_chat(chat_id)}


@app.get("/chats")
def list_chats() -> dict[str, Any]:
    return {"chats": db.list_chats()}


@app.get("/chats/{chat_id}")
def get_chat(chat_id: int) -> dict[str, Any]:
    chat = db.get_chat(chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    messages = []
    for message in db.list_messages(chat_id):
        citations = db.get_citations(message["id"])
        messages.append({**message, "citations": citations})
    return {"chat": chat, "messages": messages}


@app.delete("/chats/{chat_id}")
def delete_chat(chat_id: int) -> dict[str, Any]:
    if not db.get_chat(chat_id):
        raise HTTPException(status_code=404, detail="Chat not found")
    db.delete_chat(chat_id)
    return {"deleted": chat_id}


@app.post("/chats/{chat_id}/ask")
def ask(chat_id: int, payload: AskRequest) -> dict[str, Any]:
    if not db.get_chat(chat_id):
        raise HTTPException(status_code=404, detail="Chat not found")
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is required")

    history = [
        {"role": m["role"], "content": m["content"]}
        for m in db.list_messages(chat_id)[-12:]
    ]
    prior_questions = [
        m["content"] for m in history if m["role"] == "user"
    ][-3:]
    retrieval_query = " ".join(prior_questions + [question])

    evidence = retriever.retrieve(retrieval_query, payload.document_ids)
    result = answer_service.answer(question, evidence, history)

    db.insert_message(chat_id, "user", question)
    db.insert_message(
        chat_id, "assistant", result.answer,
        status="Failed" if result.service_error else "Sent",
        citations=result.citations,
    )

    response = result.to_dict()
    response["evidence_count"] = len(evidence)
    return JSONResponse(content=response)


frontend_dist = Path("frontend/dist")
if (frontend_dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="assets")

    @app.get("/ui")
    def ui():
        index = frontend_dist / "index.html"
        if index.exists():
            return FileResponse(str(index))
        raise HTTPException(status_code=404, detail="Frontend build not found")

    @app.get("/app/{full_path:path}")
    def spa(full_path: str):
        return ui()
