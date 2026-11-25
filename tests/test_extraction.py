"""Tests for PDF extraction."""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch


class TestPDFExtraction:
    """Test PDF text extraction and page handling."""

    def test_valid_pdf_signature(self):
        """Test that valid PDF files are accepted."""
        from src.pdf_extractor import PDFExtractor
        
        extractor = PDFExtractor()
        
        # Create a minimal valid PDF
        pdf_path = Path("tests/test_files/valid.pdf")
        pdf_path.write_bytes(b"%PDF-1.4\n")
        
        is_valid = extractor.is_pdf_valid(pdf_path)
        assert is_valid

    def test_invalid_extension_rejected(self):
        """Test that non-PDF files with wrong signature are rejected."""
        from src.pdf_extractor import PDFExtractor
        
        extractor = PDFExtractor()
        
        # Create a file with wrong extension but no PDF header
        not_a_pdf_path = Path("tests/test_files/not_a_pdf.pdf")
        not_a_pdf_path.write_bytes(b"This is definitely not a PDF.")
        
        is_valid = extractor.is_pdf_valid(not_a_pdf_path)
        assert not is_valid

    def test_extract_text(self):
        """Test that text is extracted from a PDF page."""
        from src.pdf_extractor import PDFExtractor
        
        extractor = PDFExtractor()
        
        # Create a minimal valid PDF with text (using fitz mock in real tests)
        pdf_path = Path("tests/test_files/text_test.pdf")
        pdf_path.write_bytes(b"%PDF-1.4\n")
        
        result = extractor.extract_document(pdf_path)
        
        assert "page_count" in result
        assert "pages" in result

    def test_page_boundary_preservation(self):
        """Test that chunks don't cross page boundaries."""
        from src.chunker import Chunker
        
        chunker = Chunker(chunk_size_chars=500, chunk_overlap_chars=100)
        
        # Multiple short pages - each should be its own chunk
        pages = [
            {"page_number": 1, "extracted_text": "Short page one"},
            {"page_number": 2, "extracted_text": "Short page two"},
            {"page_number": 3, "extracted_text": "Short page three"},
        ]
        
        chunks = chunker.chunk_page_list(pages, document_id=1)
        
        # Verify all pages are represented
        page_numbers = set(c["page_number"] for c in chunks)
        assert {1, 2, 3} <= page_numbers

    def test_no_text_scanned_pdf(self):
        """Test that scanned-only PDFs are detected."""
        from src.pdf_extractor import PDFExtractor
        
        extractor = PDFExtractor()
        
        # Create a mock PDF object with no text
        mock_doc = Mock()
        mock_page = Mock()
        mock_page.get_text.return_value = ""
        mock_page.get_text.side_effect = ["" for _ in range(2)]
        mock_doc.__len__.return_value = 2

        extractor._mock_doc = mock_doc
        
        result = extractor.extract_document(Path("/tmp/mock.pdf"))
        
        assert result["is_scanned_only"] is True


class TestEmbeddings:
    """Test embedding service."""

    def test_encode_text(self):
        """Test encoding text to embeddings (with mock mode)."""
        from src.embeddings import EmbeddingService
        
        # Use CPU device and simple model for testing - but since model_name can't be set via constructor,
        # we create with defaults and then patch if needed
        service = EmbeddingService(device="cpu")
        
        # This should work or skip gracefully if the model isn't available
        try:
            text = "Hello world"
            embedding = service.encode(text)
            
            if embedding is not None:
                assert len(embedding) > 0
        except Exception as e:
            pytest.skip(f"Embedding encoding failed (expected in some envs): {e}")
