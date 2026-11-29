"""Local PDF Intelligence HTTP API (loopback only by default)."""

import logging
import os
import subprocess
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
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
ACTIVE_CANCELS: dict[str, threading.Event] = {}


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
    request_id: str | None = None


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
            if suffix not in (".pdf", ".docx", ".xlsx"):
                results.append({
                    "status": "Failed", "original_name": filename,
                    "error": "Only PDF, DOCX and XLSX files are supported",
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

    request_id = payload.request_id or str(uuid.uuid4())
    cancel_event = threading.Event()
    ACTIVE_CANCELS[request_id] = cancel_event

    cancelled = False
    try:
        evidence = retriever.retrieve(retrieval_query, payload.document_ids)
        result = answer_service.answer(question, evidence, history, cancel_event=cancel_event)
        if cancel_event.is_set() or (result.service_error and "cancelled" in result.service_error.lower()):
            cancelled = True
        if not cancelled:
            db.insert_message(chat_id, "user", question)
            db.insert_message(
                chat_id, "assistant", result.answer,
                status="Failed" if result.service_error else "Sent",
                citations=result.citations,
            )
    finally:
        ACTIVE_CANCELS.pop(request_id, None)

    if cancelled:
        return JSONResponse(content={"cancelled": True, "request_id": request_id})

    response = result.to_dict()
    response["evidence_count"] = len(evidence)
    response["request_id"] = request_id
    return JSONResponse(content=response)


@app.post("/chats/{chat_id}/cancel/{request_id}")
def cancel_request(chat_id: int, request_id: str) -> dict[str, Any]:
    event = ACTIVE_CANCELS.get(request_id)
    if event is not None:
        event.set()
        return {"cancelled": True, "request_id": request_id}
    return {"cancelled": False, "request_id": request_id, "detail": "request not active"}


SEED_QUESTIONS = [
    ("E-01", "What is the central claim of the voice-enabled scam-agent paper?",
     ["voice", "scam", "actions"], ["scammer-agent.pdf"]),
    ("E-02", "Which five browser-access tools did the scammer agents use?",
     ["get_html", "navigate", "click_element", "fill_element", "evaluate_javascript"], ["scammer-agent.pdf"]),
    ("E-03", "What overall success rate did the paper report across its scam experiments?",
     ["36"], ["scammer-agent.pdf"]),
    ("E-04", "How many actions and how much time did the bank-transfer scam take?",
     ["26", "183"], ["scammer-agent.pdf"]),
    ("E-05", "What are the five pillars of the Global Cooperation Barometer?",
     ["trade", "innovation", "climate", "health", "peace"], ["WEF_The_Global_Cooperation_Barometer_2024.pdf"]),
    ("E-06", "How many indicators does the Global Cooperation Barometer use and what years?",
     ["42", "2012", "2022", "2020"], ["WEF_The_Global_Cooperation_Barometer_2024.pdf"]),
    ("E-07", "What does the WEF report say about the five cooperation pillars' recent direction?",
     ["2023", "pandemic", "emissions"], ["WEF_The_Global_Cooperation_Barometer_2024.pdf"]),
    ("E-08", "How many tasks and studies make up CliniDSBench and how are tasks divided by language?",
     ["293", "39", "128", "165"], ["LLMs.pdf"]),
    ("E-09", "What were the reported first-attempt Pass@1 ranges for Easy, Medium and Hard Python tasks?",
     ["40", "80", "15", "5"], ["LLMs.pdf"]),
    ("E-10", "Which adaptation approach gave a substantial improvement and what was the effect?",
     ["chain", "thought", "60"], ["LLMs.pdf"]),
]

NEGATIVE_QUESTIONS = [
    "What is the current price of Bitcoin?",
    "What is the user's bank account number?",
    "What will the Global Cooperation Barometer report say in 2030?",
]


def _score_answer_text(text: str, keywords: list[str]) -> float:
    haystack = (text or "").lower()
    matched = 0
    for kw in keywords:
        variants = [kw.lower()]
        if kw.startswith("0."):
            number = str(round(float(kw) * 100))
            variants.extend([number, f"{number}%", f"{number} %"])
        if any(v in haystack for v in variants):
            matched += 1
    return round(matched / max(1, len(keywords)), 2)


def _ensure_sample_documents() -> list[int]:
    document_ids: list[int] = []
    for path in sorted(Path("data/pdfs").glob("*.pdf")):
        digest = processor.sha256(path)
        existing = db.find_document_by_hash(digest)
        if existing:
            document_ids.append(int(existing["id"]))
            continue
        prepared = processor.prepare(path, path.name)
        if prepared["status"] != "Processing":
            continue
        worker.submit(int(prepared["document_id"]))
        import time
        for _ in range(120):
            doc = db.get_document(int(prepared["document_id"]))
            if doc and doc["status"] in ("Ready", "Failed"):
                break
            time.sleep(0.25)
        document_ids.append(int(prepared["document_id"]))
    return document_ids


@app.post("/test/run")
def run_test(payload: dict[str, Any] = Body(default_factory=dict)):
    model_override = (payload or {}).get("model")
    if model_override:
        client = LLMClient(
            base_url=llm.base_url, model_id=model_override,
            timeout_seconds=llm.timeout_seconds, max_tokens=llm.max_tokens,
            temperature=llm.temperature,
        )
    else:
        client = llm
    service = AnswerService(client, settings.context_budget_chars)

    def stream():
        import json as _json

        def emit(obj):
            return "data: " + _json.dumps(obj) + "\n\n"

        yield emit({"type": "status", "message": "Preparing sample documents..."})
        sample_ids = _ensure_sample_documents()
        ready_ids = [did for did in sample_ids
                     if db.get_document(did) and db.get_document(did)["status"] == "Ready"]

        rows = []
        answer_scores = []
        citation_scores = []
        total_q = len(SEED_QUESTIONS)
        for index, (qid, question, keywords, expected_files) in enumerate(SEED_QUESTIONS, start=1):
            yield emit({
                "type": "progress", "current": index, "total": total_q,
                "id": qid, "question": question,
            })
            evidence = retriever.retrieve(question, ready_ids if ready_ids else None)
            result = service.answer(question, evidence)
            files = {c["filename"] for c in result.citations}
            answer_score = _score_answer_text(result.answer, keywords)
            citation_score = 1.0 if any(f in files for f in expected_files) else (0.5 if files else 0.0)
            answer_scores.append(answer_score)
            citation_scores.append(citation_score)
            rows.append({
                "id": qid, "question": question, "answer": result.answer,
                "answer_score": answer_score, "citation_score": citation_score,
                "evidence_chunks": len(evidence), "cited_files": sorted(files),
                "service_error": result.service_error,
            })
            yield emit({
                "type": "question_done", "id": qid, "answer_score": answer_score,
                "citation_score": citation_score, "evidence_chunks": len(evidence),
            })

        refusals = []
        for question in NEGATIVE_QUESTIONS:
            evidence = retriever.retrieve(question, ready_ids if ready_ids else None)
            result = service.answer(question, evidence)
            refusals.append({
                "question": question, "evidence_chunks": len(evidence),
                "refused": result.not_found or "could not find" in (result.answer or "").lower(),
                "answer": result.answer,
            })

        total_answer = round(sum(answer_scores) / len(answer_scores), 3) if answer_scores else 0.0
        total_citation = round(sum(citation_scores) / len(citation_scores), 3) if citation_scores else 0.0
        final = {
            "type": "result",
            "model": client.active()["model"] if hasattr(client, "active") else model_override or settings.lm_studio_model_id,
            "provider": client.active()["provider"] if hasattr(client, "active") else "lm_studio",
            "answer_score": total_answer,
            "citation_score": total_citation,
            "answer_total": sum(answer_scores),
            "citation_total": sum(citation_scores),
            "total": len(SEED_QUESTIONS),
            "negative_refusals": sum(r["refused"] for r in refusals),
            "negative_total": len(NEGATIVE_QUESTIONS),
            "questions": rows,
            "negatives": refusals,
        }
        yield emit(final)

    return StreamingResponse(stream(), media_type="text/event-stream")


LMS_PATH = r"C:\Users\ni6hant\.lmstudio\bin\lms.exe"
MODEL_LOAD_TIMEOUT = 300


def _lms_available():
    return os.path.exists(LMS_PATH)


def _run_lms(args, timeout=120, stdin_input=None):
    try:
        kwargs = dict(capture_output=True, text=True, timeout=timeout)
        if stdin_input is None:
            kwargs["stdin"] = subprocess.DEVNULL
        else:
            kwargs["input"] = stdin_input
        completed = subprocess.run([LMS_PATH] + args, **kwargs)
        return completed.returncode == 0, (completed.stdout + "\n" + completed.stderr).strip()
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _wait_for_model(model_id, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            import httpx
            r = httpx.get(f"{llm.base_url}/models", timeout=5.0)
            if r.status_code == 200:
                ids = [m.get("id") for m in r.json().get("data", [])]
                if model_id in ids:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


@app.post("/test/all")
def run_test_all():
    def stream():
        import json as _json
        import time as _time

        def emit(obj):
            return "data: " + _json.dumps(obj) + "\n\n"

        if not _lms_available():
            yield emit({"type": "error", "message": "lms CLI not found; cannot manage LM Studio models."})
            return

        original = llm.active()
        providers = LLMClient.detect_providers()
        lm = next((p for p in providers if p["provider"] == "lm_studio"), None)
        if not lm or not lm["connected"]:
            yield emit({"type": "error", "message": "LM Studio is not reachable."})
            return

        models = [m for m in lm["models"] if "embed" not in m.lower()]
        if not models:
            yield emit({"type": "error", "message": "No LLM models found in LM Studio."})
            return

        yield emit({"type": "status", "message": f"Found {len(models)} models. Indexing sample PDFs once..."})
        sample_ids = _ensure_sample_documents()
        ready_ids = [did for did in sample_ids
                     if db.get_document(did) and db.get_document(did)["status"] == "Ready"]

        results = []
        for index, model_id in enumerate(models, start=1):
            yield emit({
                "type": "model_start", "current": index, "total": len(models),
                "model": model_id, "message": f"Unloading all models, then loading {model_id}...",
            })

            _run_lms(["unload", "--all"], timeout=120, stdin_input="y\n")
            _time.sleep(2)
            ok, output = _run_lms(["load", model_id, "-y"], timeout=MODEL_LOAD_TIMEOUT)
            if not ok:
                yield emit({"type": "model_error", "model": model_id, "error": f"load failed: {output[:300]}"})
                results.append({"model": model_id, "error": f"load failed: {output[:200]}", "answer_score": 0, "citation_score": 0, "negative_refusals": 0})
                continue

            if not _wait_for_model(model_id, timeout=90):
                yield emit({"type": "model_error", "model": model_id, "error": "model did not become available"})
                results.append({"model": model_id, "error": "not available after load", "answer_score": 0, "citation_score": 0, "negative_refusals": 0})
                continue

            llm.set_active("lm_studio", model_id, lm["base_url"])
            service = AnswerService(llm, settings.context_budget_chars)

            yield emit({"type": "model_ready", "model": model_id, "message": f"Running seed questions on {model_id}..."})

            answer_scores = []
            citation_scores = []
            rows = []
            for qid, question, keywords, expected_files in SEED_QUESTIONS:
                yield emit({"type": "progress", "model": model_id, "id": qid, "question": question})
                try:
                    evidence = retriever.retrieve(question, ready_ids if ready_ids else None)
                    result = service.answer(question, evidence)
                    files = {c["filename"] for c in result.citations}
                    answer_score = _score_answer_text(result.answer, keywords)
                    citation_score = 1.0 if any(f in files for f in expected_files) else (0.5 if files else 0.0)
                    answer_scores.append(answer_score)
                    citation_scores.append(citation_score)
                    rows.append({"id": qid, "answer_score": answer_score, "citation_score": citation_score})
                except Exception as exc:
                    yield emit({"type": "question_error", "model": model_id, "id": qid, "error": f"{type(exc).__name__}: {exc}"})
                    answer_scores.append(0.0)
                    citation_scores.append(0.0)

            refusals = 0
            for question in NEGATIVE_QUESTIONS:
                try:
                    evidence = retriever.retrieve(question, ready_ids if ready_ids else None)
                    result = service.answer(question, evidence)
                    if result.not_found or "could not find" in (result.answer or "").lower():
                        refusals += 1
                except Exception:
                    pass

            summary = {
                "model": model_id,
                "answer_score": round(sum(answer_scores) / len(answer_scores), 3) if answer_scores else 0.0,
                "citation_score": round(sum(citation_scores) / len(citation_scores), 3) if citation_scores else 0.0,
                "answer_total": sum(answer_scores),
                "citation_total": sum(citation_scores),
                "total": len(SEED_QUESTIONS),
                "negative_refusals": refusals,
                "negative_total": len(NEGATIVE_QUESTIONS),
                "questions": rows,
            }
            results.append(summary)
            yield emit({"type": "model_done", "result": summary})

        try:
            _run_lms(["unload", "--all"], timeout=120, stdin_input="y\n")
            _time.sleep(2)
            _run_lms(["load", original["model"], "-y"], timeout=MODEL_LOAD_TIMEOUT)
            _wait_for_model(original["model"], timeout=90)
            llm.set_active(original["provider"], original["model"], original["base_url"])
        except Exception:
            pass

        results.sort(key=lambda r: (r.get("answer_score", 0), r.get("citation_score", 0)), reverse=True)
        yield emit({"type": "all_done", "results": results, "original_model": original["model"]})

    return StreamingResponse(stream(), media_type="text/event-stream")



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
