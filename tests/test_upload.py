"""Tests for document upload."""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch


@pytest.fixture
def db():
    """Create a fresh database for each test."""
    from src.database import Database
    
    test_db_path = Path("tests/test_database.db")
    if test_db_path.exists():
        try:
            test_db_path.unlink()
        except PermissionError:
            pass  # Another process may have it open
    
    db = Database(test_db_path)
    yield db


class TestDocumentUpload:
    """Test document upload and processing."""

    def test_create_document_record(self, db):
        """Test creating a new document record."""
        doc_id = db.create_document(
            original_name="test.pdf",
            stored_path="/tmp/test.pdf",
            sha256="abc123",
            size_bytes=1024
        )
        assert doc_id is not None

    def test_update_document_status(self, db):
        """Test updating document status."""
        doc_id = db.create_document(
            original_name="test.pdf",
            stored_path="/tmp/test.pdf",
            sha256="abc123",
            size_bytes=1024
        )

        # Initially Processing
        assert db.get_document(doc_id)["status"] == "Processing"

        # Update to Ready
        db.update_document_status(doc_id, "Ready")
        doc = db.get_document(doc_id)
        assert doc["status"] == "Ready"

        # Update to Failed
        db.update_document_status(doc_id, "Failed", "Test error")
        doc = db.get_document(doc_id)
        assert doc["status"] == "Failed"
        assert doc["error_message"] == "Test error"
