"""API-level integration tests using an isolated app harness."""

import pytest
from fastapi.testclient import TestClient

from src import main
from tests.conftest import index_document


class FakeClient:
    def __init__(self, reply="The answer is in the document [S1]."):
        self.reply = reply
        self._active = {"provider": "lm_studio", "model": "nvidia/nemotron-3-nano-4b", "base_url": "http://127.0.0.1:1234/v1"}

    def complete(self, messages, cancel_event=None):
        return self.reply

    def health_check(self):
        return {
            "connected": True,
            "provider": "lm_studio",
            "configured_model": "nvidia/nemotron-3-nano-4b",
            "available_models": ["nvidia/nemotron-3-nano-4b"],
            "model_loaded": True,
        }

    def active(self):
        return dict(self._active)

    def set_active(self, provider, model, base_url=None):
        self._active = {"provider": provider, "model": model, "base_url": base_url or "http://127.0.0.1:1234/v1"}

    @staticmethod
    def detect_providers():
        return [{"provider": "lm_studio", "connected": True, "models": ["nvidia/nemotron-3-nano-4b"], "base_url": "http://127.0.0.1:1234/v1"}]


@pytest.fixture
def client(settings, monkeypatch):
    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(main, "db", __import__("src.database", fromlist=["Database"]).Database(settings.db_path))
    monkeypatch.setattr(main, "processor", __import__("src.document_processor", fromlist=["DocumentProcessor"]).DocumentProcessor(
        main.db, main.PDFExtractor(), main.Chunker(settings.chunk_size_chars, settings.chunk_overlap_chars),
        main.embedder, settings,
    ))
    monkeypatch.setattr(main, "retriever", __import__("src.retrieval", fromlist=["RetrievalService"]).RetrievalService(
        main.db, main.embedder, settings.retrieval_top_k, settings.context_budget_chars
    ))
    monkeypatch.setattr(main, "llm", FakeClient())
    monkeypatch.setattr(main, "answer_service", __import__("src.answer_service", fromlist=["AnswerService"]).AnswerService(
        main.llm, settings.context_budget_chars
    ))
    monkeypatch.setattr(main, "worker", __import__("src.worker", fromlist=["IndexingWorker"]).IndexingWorker(
        main.db, main.processor, 1
    ))
    with TestClient(main.app) as test_client:
        yield test_client


def test_health_and_status(client):
    assert client.get("/").json()["status"] == "ok"
    status = client.get("/api/status").json()
    assert status["backend"] == "running"
    assert status["lm_studio"]["configured_model"] == "nvidia/nemotron-3-nano-4b"


def test_upload_list_answer_delete(client):
    with open("data/pdfs/scammer-agent.pdf", "rb") as handle:
        upload = client.post("/documents", files=[
            ("files", ("scammer-agent.pdf", handle, "application/pdf"))
        ]).json()
    assert upload["processing"] == 1
    doc_id = upload["results"][0]["document_id"]

    import time
    for _ in range(60):
        doc = next((d for d in client.get("/documents").json()["documents"] if d["id"] == doc_id), None)
        if doc and doc["status"] in ("Ready", "Failed"):
            break
        time.sleep(0.25)
    assert doc["status"] == "Ready"

    chat_id = client.post("/chats", json={"title": "qa"}).json()["chat"]["id"]
    answer = client.post(f"/chats/{chat_id}/ask", json={
        "question": "Which browser tools were used?"
    }).json()
    assert answer["citations"]
    citation = answer["citations"][0]
    assert citation["filename"] == "scammer-agent.pdf"
    assert citation["page_number"] >= 1
    assert citation["excerpt"]

    chunks = client.get(f"/documents/{doc_id}/chunks").json()["chunks"]
    assert chunks
    detail = client.get(f"/chunks/{chunks[-1]['id']}").json()["chunk"]
    assert detail["page_number"] == 5
    assert "embedding" not in detail

    assert client.delete(f"/documents/{doc_id}").json()["deleted"] == doc_id
    assert client.get("/documents").json()["documents"] == []


def test_non_pdf_upload_rejected(client):
    result = client.post("/documents", files=[
        ("files", ("bad.txt", b"not a pdf", "text/plain"))
    ]).json()
    assert result["failed"] == 1


def test_not_found_flow(client, monkeypatch):
    monkeypatch.setattr(main, "answer_service", __import__("src.answer_service", fromlist=["AnswerService"]).AnswerService(
        FakeClient("I could not find this in your documents."), 9000
    ))
    chat_id = client.post("/chats", json={}).json()["chat"]["id"]
    answer = client.post(f"/chats/{chat_id}/ask", json={"question": "Bitcoin price?"}).json()
    assert answer["not_found"] is True
    assert answer["answer"] == "I could not find this in your documents."


def test_ui_is_served(client):
    response = client.get("/ui")
    assert response.status_code == 200
    assert "root" in response.text
