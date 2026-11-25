"""Retrieval tests: FTS, vectors, Ready-only, filters, and multi-document."""

from tests.conftest import index_document


def _seed(db, processor, make_pdf, name, pages):
    path = make_pdf(name, pages)
    prepared, result = index_document(db, processor, path, name)
    assert result["status"] == "Ready"
    return prepared["document_id"]


def test_fts_exact_identifier(db, processor, make_pdf, embedder):
    from src.retrieval import RetrievalService

    _seed(db, processor, make_pdf, "ids.pdf", ["identifier ZQ-9931 appears here"])
    svc = RetrievalService(db, embedder)
    hits = svc.lexical_only("ZQ-9931")
    assert hits
    assert "ZQ-9931" in hits[0]["text"]


def test_semantic_and_lexical_fusion(db, processor, make_pdf, embedder):
    from src.retrieval import RetrievalService

    _seed(db, processor, make_pdf, "sem.pdf", [
        "The five pillars are trade, innovation, climate, health and peace"
    ])
    svc = RetrievalService(db, embedder)
    hits = svc.retrieve("five pillars of cooperation")
    assert hits
    assert hits[0]["source_id"] == "S1"
    assert hits[0]["page_number"] == 1


def test_only_ready_documents_are_retrievable(db, processor, make_pdf, embedder):
    from src.retrieval import RetrievalService

    path = make_pdf("processing.pdf", ["hidden marker word"])
    prepared, result = index_document(db, processor, path, "processing.pdf")
    assert result["status"] == "Ready"
    svc = RetrievalService(db, embedder)
    assert svc.retrieve("hidden marker word")

    db.update_document_status(prepared["document_id"], "Processing")
    assert svc.retrieve("hidden marker word") == []


def test_document_filter(db, processor, make_pdf, embedder):
    from src.retrieval import RetrievalService

    doc_a = _seed(db, processor, make_pdf, "a.pdf", ["alpha unique token"])
    doc_b = _seed(db, processor, make_pdf, "b.pdf", ["beta unique token"])
    svc = RetrievalService(db, embedder)
    hits = svc.retrieve("unique token", document_ids=[doc_a])
    assert hits
    assert all(h["document_id"] == doc_a for h in hits)
    assert all(h["document_id"] != doc_b for h in hits)


def test_multi_document_retrieval(db, processor, make_pdf, embedder):
    from src.retrieval import RetrievalService

    _seed(db, processor, make_pdf, "one.pdf", ["scam success rate 36 percent"])
    _seed(db, processor, make_pdf, "two.pdf", ["coding benchmark pass at 1 accuracy"])
    hits = RetrievalService(db, embedder).retrieve("scam success rate coding benchmark accuracy")
    assert len({h["document_id"] for h in hits}) >= 2


def test_empty_query_returns_no_results(db, embedder):
    from src.retrieval import RetrievalService

    assert RetrievalService(db, embedder).retrieve("") == []


def test_deleted_document_not_retrievable(db, processor, make_pdf, embedder, settings, tmp_path):
    from src.retrieval import RetrievalService
    from pathlib import Path

    doc_id = _seed(db, processor, make_pdf, "gone.pdf", ["secret marker token"])
    assert RetrievalService(db, embedder).retrieve("secret marker token")
    stored = Path(db.get_document(doc_id)["stored_path"])
    db.mark_document_unavailable(doc_id)
    db.delete_document(doc_id)
    stored.unlink(missing_ok=True)
    assert RetrievalService(db, embedder).retrieve("secret marker token") == []
