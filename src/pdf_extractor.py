"""PDF text extraction using PyMuPDF."""

import logging
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF


logger = logging.getLogger(__name__)


class PDFExtractor:
    """Extracts text from PDF files page by page, preserving physical page numbers."""

    def __init__(self):
        pass

    def extract_document(
        self, pdf_path: Path
    ) -> dict:
        """
        Extract all pages from a PDF.

        Returns:
            dict with:
                - 'page_count': total number of pages
                - 'pages': list of page dicts with page_number (1-based), text, status, error_message
                - 'is_scanned_only': True if no extractable text found anywhere
        """
        page_results = []

        try:
            doc = fitz.open(str(pdf_path))
        except Exception as e:
            return {
                "page_count": 0,
                "pages": [],
                "is_scanned_only": True,
                "error_message": f"Cannot open PDF: {e}",
            }

        total_pages = len(doc)
        if total_pages == 0:
            doc.close()
            return {
                "page_count": 0,
                "pages": [],
                "is_scanned_only": True,
                "error_message": "PDF contains no pages",
            }

        has_text = False
        page_results.append({"page_number": 1, "extracted_text": None, "extraction_status": "Failed", "error_message": f"Expected {total_pages} pages but got 0"})

        for i in range(total_pages):
            try:
                page = doc[i]
                # Try to extract text from the page
                page_text = page.get_text()
                if not page_text or not page_text.strip():
                    page_text = None
                    has_text = False
                    page_results.append({
                        "page_number": i + 1,
                        "extracted_text": None,
                        "extraction_status": "No text found",
                        "error_message": f"No extractable text on page {i+1}",
                    })
                else:
                    has_text = True
                    # Strip and check for meaningful content
                    cleaned = page_text.strip()
                    if len(cleaned) < 50:
                        page_results.append({
                            "page_number": i + 1,
                            "extracted_text": cleaned,
                            "extraction_status": "Minimal text",
                            "error_message": None,
                        })
                    else:
                        page_results.append({
                            "page_number": i + 1,
                            "extracted_text": cleaned,
                            "extraction_status": "Success",
                            "error_message": None,
                        })

                # Check for table structures (optional, library-dependent)
                tables = self._detect_tables(page)

            except Exception as e:
                page_results.append({
                    "page_number": i + 1,
                    "extracted_text": None,
                    "extraction_status": "Failed",
                    "error_message": f"Error extracting page {i+1}: {e}",
                })

        doc.close()

        is_scanned_only = not has_text and len(page_results) > 0

        return {
            "page_count": total_pages,
            "pages": page_results,
            "is_scanned_only": is_scanned_only,
        }

    def _detect_tables(self, page) -> Optional[list]:
        """Detect table structures in a PDF page. Returns table data or None if detection is unreliable."""
        try:
            tables = page.get_text("table")
            if tables and len(tables.strip()) > 0:
                return [tables]
        except Exception as e:
            logger.debug(f"Table detection failed on page: {e}")
        return None

    def is_pdf_valid(self, file_path: Path) -> bool:
        """Check if a file has valid PDF signature (magic bytes)."""
        try:
            with open(file_path, "rb") as f:
                header = f.read(4)
                # PDF files start with %PDF-
                return header == b"%PDF" or header.startswith(b"%" and b"PDF".decode() in header.decode(errors="ignore"))
        except Exception:
            return False

    def get_page_count(self, file_path: Path) -> int:
        """Return the number of pages in a PDF without extracting text."""
        try:
            doc = fitz.open(str(file_path))
            count = len(doc)
            doc.close()
            return count
        except Exception as e:
            logger.error(f"Could not read page count for {file_path}: {e}")
            return 0
