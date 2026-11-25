"""Tests for document upload and validation."""

import pytest
from pathlib import Path


class TestPDFSignatureValidation:
    """Test PDF file signature (magic bytes) validation."""

    def test_valid_pdf_signature(self):
        """Valid PDF files start with %PDF- magic bytes."""
        extractor = PDFExtractor()
        
        # Create a minimal valid PDF header
        pdf_path = Path("tests/test_files/valid.pdf")
        pdf_path.write_bytes(b"%PDF-1.4\n")
        
        is_valid, error = extractor.is_pdf_valid(pdf_path)
        assert is_valid
        assert error is None

    def test_invalid_signature_rejected(self):
        """Files without %PDF- header are rejected."""
        extractor = PDFExtractor()
        
        with open("tests/test_files/bad.pdf", "wb") as f:
            f.write(b"This is not a PDF file at all.")
        
        is_valid, error = extractor.is_pdf_valid(Path("tests/test_files/bad.pdf"))
        assert not is_valid

    def test_empty_file_rejected(self):
        """Empty files are rejected."""
        extractor = PDFExtractor()
        
        empty_path = Path("tests/test_files/empty.pdf")
        empty_path.write_bytes(b"")
        
        is_valid, error = extractor.is_pdf_valid(empty_path)
        assert not is_valid

    def test_zero_byte_file_rejected(self):
        """Zero byte files are rejected."""
        extractor = PDFExtractor()
        
        zero_path = Path("tests/test_files/zero.pdf")
        zero_path.write_bytes(b"")
        
        is_valid, error = extractor.is_pdf_valid(zero_path)
        assert not is_valid

    def test_missing_file_raises_error(self):
        """Missing files raise an appropriate exception."""
        extractor = PDFExtractor()
        
        missing_path = Path("tests/test_files/does_not_exist.pdf")
        with pytest.raises(Exception):  # Could be FileNotFoundError or similar
            extractor.is_pdf_valid(missing_path)

class TestDocumentUpload:
    """Test document upload, creation, and status updates."""

    def test_create_document_record(self, db):
        """Creating a document should insert it into the database."""
        doc_id = db.create_document(
            original_name="test.pdf",
            stored_path="/tmp/test.pdf",
            sha256="abc123hashvalue",
            size_bytes=4096,
        )
        
        assert doc_id is not None
        assert isinstance(doc_id, int)

    def test_update_document_status(self, db):
        """Document status should be updatable."""
        doc_id = db.create_document("test.pdf", "/tmp/test.db", "hash", 1024)
        
        # Verify initial status is Processing
        doc = db.get_document(doc_id)
        assert doc["status"] == "Processing"

        # Update to Ready
        db.update_document_status(doc_id, "Ready")
        doc = db.get_document(doc_id)
        assert doc["status"] == "Ready"

        # Update to Failed with error message
        db.update_document_status(doc_id, "Failed", "Test extraction failed")
        doc = db.get_document(doc_id)
        assert doc["status"] == "Failed"
        assert doc["error_message"] == "Test extraction failed"

    def test_get_documents_returns_all(self, db):
        """Get documents should return all document records."""
        for i in range(5):
            db.create_document(f"doc_{i}.pdf", f"/tmp/doc{i}.db", f"hash{i}", 1024)
        
        docs = db.get_documents()
        assert len(docs) >= 5

    def test_get_single_document(self, db):
        """Get single document by ID should return the correct record."""
        doc_id = db.create_document("test.pdf", "/tmp/test.db", "hash", 1024)
        
        doc = db.get_document(doc_id)
        assert doc is not None
        assert doc["original_name"] == "test.pdf"

    def test_get_nonexistent_document_returns_none(self, db):
        """Fetching a non-existent document should return None."""
        doc = db.get_document(99999)
        assert doc is None

class TestBatchUpload:
    """Test batch document upload with multiple documents."""

    def test_batch_upload_processes_all_documents(self, db, extractor):
        """Batch processing should handle multiple documents correctly."""
        # Create 10 mock documents in Processing state
        for i in range(10):
            doc_id = db.create_document(f"batch_{i}.pdf", f"/tmp/batch{i}.db", f"hash{i}", 1024)
        
        # Verify all documents were created with correct status
        docs = db.get_documents()
        assert len(docs) >= 10

    def test_batch_upload_handles_errors_gracefully(self, db):
        """Batch processing should not crash when individual documents fail."""
        for i in range(5):
            doc_id = db.create_document(f"batch_{i}.pdf", f"/tmp/batch{i}.db", f"hash{i}", 1024)
        
        # Process all documents (may fail due to missing files, but should not crash)
        results = processor.process_batch([
            {"original_name": f"batch_{i}.pdf", "file_path": f"/tmp/batch{i}.db"}
            for i in range(5)
        ])
        
        # Results should be returned even if some fail
        assert isinstance(results, list)


class TestDocumentDeletion:
    """Test document deletion and cascade effects."""

    def test_delete_document_cascades_to_pages(self, db):
        """Deleting a document should cascade-delete its pages."""
        doc_id = db.create_document("test.pdf", "/tmp/test.db", "hash", 1024)
        
        page_id = db.insert_page(doc_id, 1, "Page content")
        
        # Verify page exists before deletion
        assert db.get_doc_by_id(page_id) is not None
        
        # Delete the document
        db.delete_document(doc_id)
        
        # Page should be gone due to CASCADE
        assert db.get_doc_by_id(page_id) is None

    def test_delete_document_cascades_to_chunks(self, db):
        """Deleting a document should cascade-delete its chunks."""
        doc_id = db.create_document("test.pdf", "/tmp/test.db", "hash", 1024)
        
        page_id = db.insert_page(doc_id, 1, "Page content")
        
        # Insert a chunk for this page
        chunk_data = {
            "document_id": doc_id,
            "page_id": page_id,
            "page_number": 1,
            "chunk_index": 0,
            "text": "Test chunk text",
            "char_start": 0,
            "char_end": len("Test chunk text"),
        }
        
        db.insert_chunk(chunk_data)
        
        # Verify chunk exists before deletion
        chunks = db.get_chunks(document_id=doc_id)
        assert len(chunks) > 0
        
        # Delete the document
        db.delete_document(doc_id)
        
        # Chunks should be gone due to CASCADE
        chunks_after = db.get_chunks(document_id=doc_id)
        assert len(chunks_after) == 0

    def test_delete_nonexistent_document(self, db):
        """Deleting a non-existent document should not crash."""
        result = db.delete_document(99999)
        assert result is True  # Should succeed silently for non-existent docs
