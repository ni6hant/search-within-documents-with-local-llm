"""Tests for PDF signature validation."""

import pytest
from pathlib import Path


class TestPDFSignatureValidation:
    """Test PDF file signature (magic bytes) validation."""

    def test_valid_pdf_signature(self):
        """Valid PDF files start with %PDF-."""
        pdf_path = Path("tests/test_files/valid.pdf")
        pdf_path.write_bytes(b"%PDF-1.4\n")
        
        is_valid, error = PDFExtractor().is_pdf_valid(pdf_path)
        assert is_valid
        assert error is None

    def test_invalid_signature_rejected(self):
        """Files without %PDF- header are rejected."""
        not_a_pdf_path = Path("tests/test_files/bad.pdf")
        not_a_pdf_path.write_bytes(b"NOT A PDF HEADER")
        
        is_valid, error = PDFExtractor().is_pdf_valid(not_a_pdf_path)
        assert not is_valid
        assert "Invalid" in str(error) or "corrupt" in error.lower()

    def test_empty_file_rejected(self):
        """Empty files are rejected."""
        empty_path = Path("tests/test_files/empty.pdf")
        empty_path.write_bytes(b"")
        
        is_valid, error = PDFExtractor().is_pdf_valid(empty_path)
        assert not is_valid
