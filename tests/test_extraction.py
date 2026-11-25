"""Extraction and chunking provenance tests."""

from pathlib import Path

from src.chunker import Chunker
from src.pdf_extractor import PDFExtractor


def test_every_page_extracted_with_one_based_numbers(make_pdf):
    path = make_pdf("three.pdf", ["page one content", "page two content", "page three content"])
    result = PDFExtractor().extract_document(Path(path))
    assert result["page_count"] == 3
    assert [p["page_number"] for p in result["pages"]] == [1, 2, 3]
    assert all(p["extracted_text"] for p in result["pages"])


def test_final_page_text_is_indexed(make_pdf):
    path = make_pdf("final.pdf", ["", "", "UNIQUE_FINAL_PAGE_MARKER"])
    result = PDFExtractor().extract_document(Path(path))
    final = result["pages"][-1]
    assert final["page_number"] == 3
    assert "UNIQUE_FINAL_PAGE_MARKER" in final["extracted_text"]


def test_chunk_preserves_page_provenance(db, processor, make_pdf):
    from tests.conftest import index_document

    path = make_pdf("prov.pdf", ["first page", "second page", "final marker page"])
    prepared, result = index_document(db, processor, path, "prov.pdf")
    assert result["status"] == "Ready"
    chunks = db.list_chunks([prepared["document_id"]])
    assert chunks
    for chunk in chunks:
        assert chunk["document_id"] == prepared["document_id"]
        assert chunk["original_name"] == "prov.pdf"
        assert 1 <= chunk["page_number"] <= 3
        assert chunk["text"].strip()
        assert chunk["embedding"] is not None
    assert any(c["page_number"] == 3 for c in chunks)


def test_chunks_never_cross_page_boundaries():
    chunker = Chunker(chunk_size_chars=200, chunk_overlap_chars=40)
    pages = [
        {"page_number": 1, "page_id": 1, "extracted_text": "alpha " * 100},
        {"page_number": 2, "page_id": 2, "extracted_text": "beta " * 100},
    ]
    chunks = chunker.chunk_page_list(pages, document_id=7, original_name="x.pdf")
    assert len(chunks) > 2
    for chunk in chunks:
        assert chunk["document_id"] == 7
        assert chunk["original_name"] == "x.pdf"
        assert chunk["page_number"] in (1, 2)
        assert chunk["page_id"] in (1, 2)
        if chunk["page_number"] == 1:
            assert "beta" not in chunk["text"]
        else:
            assert "alpha" not in chunk["text"]


def test_short_page_is_single_chunk():
    chunker = Chunker()
    chunks = chunker.chunk_page_text("short page", 1, 1, 1, "x.pdf")
    assert len(chunks) == 1
    assert chunks[0]["char_start"] == 0
    assert chunks[0]["char_end"] == len("short page")
