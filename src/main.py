"""Local PDF Intelligence - Main Application Entry Point."""

import logging
from pathlib import Path
from typing import Optional

import sqlite3
from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel

from .config import Settings
from .database import Database
from .pdf_extractor import PDFExtractor
from .chunker import Chunker
from .embeddings import EmbeddingService
from .retrieval import RetrievalService
from .llm_client import LLMClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


class DocumentUpload(BaseModel):
    original_name: str
    file_path: Optional[str] = None


class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


app = FastAPI(title="Local PDF Intelligence", version="0.1.0")

# ── Initialize components ────────────────────────────────────────
settings = Settings()
db = Database(settings.db_path)
processor = DocumentProcessor(
    db=db,
    extractor=PDFExtractor(),
    chunker=Chunker(chunk_size_chars=settings.chunk_size_chars, chunk_overlap_chars=settings.chunk_overlap_chars),
    embedding_service=EmbeddingService(model_name=settings.embedding_model_name, device=settings.embedding_device),
    upload_max_size=settings.upload_max_file_size_bytes,
)
retrieval = RetrievalService(db=db, top_k=settings.retrieval_top_k)
llm_client = LLMClient(base_url=settings.lm_studio_base_url, model_id=settings.lm_studio_model_id)


# ── Endpoints ────────────────────────────────────────────────────

@app.get("/", summary="Health check")
async def health_check():
    lm_health = llm_client.health_check()
    return {
        "status": "ok",
        "lm_studio": lm_health,
        "embedding_model": settings.embedding_model_name,
        "embedding_device": settings.embedding_device,
    }


@app.post("/documents", response_model=DocumentListResponse)
async def upload_documents(files: list[UploadFile]):
    """Upload one or more PDF files."""
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    results = processor.process_batch([
        {"original_name": f.filename, "file_path": str(f)}
        for f in files
    ])

    ready_count = sum(1 for r in results if r["status"] == "Ready")
    return DocumentListResponse(documents=results, ready_count=ready_count)


@app.get("/documents")
async def list_documents():
    docs = db.get_documents()
    return {"documents": docs, "ready_count": len(db.list_ready_documents())}


@app.delete("/documents/{document_id}")
async def delete_document(document_id: int):
    """Delete a document and all its derived data."""
    doc = db.get_document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Cancel any running jobs for this document
    jobs = db.get_jobs_by_document(document_id)
    for job in jobs:
        if job["state"] == "Processing":
            db.cancel_job(job["id"])

    db.delete_document(document_id)
    return {"message": f"Document {document_id} deleted successfully"}


@app.post("/chats", response_model=ChatMessage)
async def create_chat(title: Optional[str] = None):
    """Create a new chat session."""
    chat_id = db.create_chat(title=title)
    return ChatMessage(role="system", content=f"New chat created: {title or 'Untitled'}")


@app.post("/chats/{chat_id}/messages")
async def add_message(chat_id: int, message: ChatMessage):
    """Add a user message to a chat session."""
    db.insert_message(chat_id, role="user", content=message.content)
    return {"message_id": None}


@app.post("/chats/{chat_id}/messages/answer")
async def generate_answer(
    chat_id: int,
    user_messages: list[ChatMessage],
):
    """Generate an answer grounded in retrieved document evidence."""

    # Build conversation context (user + assistant turns)
    messages = []
    for m in user_messages:
        if m.role == "user":
            messages.append({"role": "user", "content": m.content})
        elif m.role == "assistant" and len(messages) > 0:
            messages.append({"role": "assistant", "content": m.content})

    # Retrieve evidence
    query = user_messages[-1].content
    evidence_chunks = retrieval.retrieve(query)

    if not evidence_chunks:
        return JSONResponse(
            status_code=200,
            content={"answer": None, "citations": [], "reason": "No supporting evidence found"},
        )

    # Build prompt with evidence
    context_parts = [f"Document 1:\n{evidence_chunks[0]['text']}"]
    for i in range(1, min(len(evidence_chunks), 5)):
        context_parts.append(f"\nDocument {i+1}:\n{evidence_chunks[i]['text']}")

    system_prompt = (
        "You are a local PDF intelligence assistant. Answer only from the provided document excerpts.\n"
        "Do not use external knowledge or model pretraining to fill missing facts.\n"
        "If evidence does not answer the question, state: 'I could not find this in your documents.'\n"
    )

    prompt = system_prompt + "\n\nEvidence:\n" + "\n".join(context_parts)

    # Call LLM
    completion = llm_client.get_completion(
        messages=[{"role": "user", "content": prompt}],
        model_id=settings.lm_studio_model_id,
        temperature=0.3,
        max_tokens=256,
    )

    assistant_content = completion.get("choices", [{}])[0].get("message", {}).get("content", "")

    # Parse answer and citations from response (simplified)
    citation_ids = []  # Would parse from model output

    db.insert_message(chat_id, role="assistant", content=assistant_content)

    return {
        "answer": assistant_content,
        "citations": [Citation(source_id=cid) for cid in citation_ids],
    }


@app.get("/api/v1/health")
async def api_health():
    """Detailed API health check."""
    lm_status = llm_client.health_check()
    return {
        "backend": "running",
        "database": str(db.db_path),
        "lm_studio": lm_status,
        "embedding_model": settings.embedding_model_name,
    }
