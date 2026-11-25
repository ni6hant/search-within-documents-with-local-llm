"""Pipeline, batch, persistence, deletion, and recovery tests."""

from pathlib import Path

from tests.conftest import index_document


def test_batch_of_ten_independent_results(db, processor, make_pdf):
    results = []
    for i in range(10):
        path = make_pdf(f"batch_{i}.pdf", [f"document {i} content"])
        prepared = processor.prepare(path, f"batch_{i}.pdf")
        result = processor.index_document(prepared["document_id"])
        results.append(result)
    assert len(results) == 10
    assert all(r["status"] == "Ready" for r in results)


def test_one_bad_file_does_not_block_batch(db, processor, make_pdf, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    bad_result = processor.prepare(bad, "bad.pdf")
    assert bad_result["status"] == "Failed"

    good, result = index_document(db, processor, make_pdf("good.pdf", ["good content"]), "good.pdf")
    assert result["status"] == "Ready"


def test_duplicate_upload_detected(db, processor, make_pdf):
    path = make_pdf("dup.pdf", ["identical content for hashing"])
    first = processor.prepare(path, "dup.pdf")
    second = processor.prepare(path, "dup.pdf")
    assert first["status"] == "Processing"
    assert second["status"] == "Duplicate"


def test_no_text_document_fails_with_ocr_message(db, processor, make_pdf):
    path = make_pdf("blank.pdf", ["", ""])
    prepared = processor.prepare(path, "blank.pdf")
    result = processor.index_document(prepared["document_id"])
    assert result["status"] == "Failed"
    assert "OCR" in result["error"]


def test_persistence_across_restart(db, processor, make_pdf, settings):
    from src.database import Database

    path = make_pdf("persist.pdf", ["persistent content marker"])
    prepared, result = index_document(db, processor, path, "persist.pdf")
    assert result["status"] == "Ready"

    reopened = Database(settings.db_path)
    assert reopened.get_document(prepared["document_id"])["status"] == "Ready"
    assert reopened.list_chunks([prepared["document_id"]])
    assert reopened.search_fts("persistent")


def test_chat_history_survives_restart(db, settings):
    from src.database import Database

    chat_id = db.create_chat("persisted")
    message_id = db.insert_message(chat_id, "user", "remember me")
    reopened = Database(settings.db_path)
    assert reopened.get_chat(chat_id)["title"] == "persisted"
    assert reopened.list_messages(chat_id)[0]["id"] == message_id


def test_deletion_removes_file_and_derived_data(db, processor, make_pdf, embedder):
    from src.retrieval import RetrievalService

    path = make_pdf("delete.pdf", ["unique delete marker"])
    prepared, result = index_document(db, processor, path, "delete.pdf")
    doc_id = prepared["document_id"]
    stored = Path(db.get_document(doc_id)["stored_path"])
    assert stored.exists()
    assert RetrievalService(db, embedder).retrieve("unique delete marker")

    db.mark_document_unavailable(doc_id)
    db.delete_document(doc_id)
    stored.unlink(missing_ok=True)

    assert not stored.exists()
    assert db.get_document(doc_id) is None
    assert db.list_chunks([doc_id]) == []
    assert db.list_pages(doc_id) == []
    assert db.search_fts("unique delete marker") == []
    assert RetrievalService(db, embedder).retrieve("unique delete marker") == []


def test_stale_jobs_recovered_on_startup(db, processor, make_pdf):
    path = make_pdf("interrupted.pdf", ["interrupted content"])
    prepared = processor.prepare(path, "interrupted.pdf")
    assert db.recover_stale_jobs() == 1
    assert db.get_document(prepared["document_id"])["status"] == "Failed"
