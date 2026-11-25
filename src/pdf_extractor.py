"""Page-aware PDF text extraction using PyMuPDF."""

import logging
from pathlib import Path
from typing import Any

import pymupdf as fitz

logger = logging.getLogger(__name__)

EXTRACTOR_VERSION = "pymupdf-page-v1"


class PDFExtractor:
    """Extract text page by page with 1-based physical page provenance."""

    def is_pdf_valid(self, path: Path) -> bool:
        try:
            with open(path, "rb") as handle:
                return handle.read(5).startswith(b"%PDF-")
        except OSError:
            return False

    def get_page_count(self, path: Path) -> int:
        try:
            with fitz.open(str(path)) as doc:
                return doc.page_count
        except Exception as exc:
            logger.warning("Could not read page count: %s", type(exc).__name__)
            return 0

    def extract_document(self, path: Path) -> dict[str, Any]:
        result: dict[str, Any] = {
            "page_count": 0,
            "pages": [],
            "is_encrypted": False,
            "is_scanned_only": False,
            "error_message": None,
        }
        try:
            doc = fitz.open(str(path))
        except Exception as exc:
            result["error_message"] = f"Cannot open PDF: {exc.__class__.__name__}: {exc}"
            return result

        with doc:
            if doc.needs_pass or doc.is_encrypted:
                result["is_encrypted"] = True
                result["error_message"] = "PDF is encrypted or password protected"
                return result

            total = doc.page_count
            result["page_count"] = total
            if total == 0:
                result["error_message"] = "PDF contains no pages"
                result["is_scanned_only"] = True
                return result

            pages: list[dict[str, Any]] = []
            for index in range(total):
                page_number = index + 1
                try:
                    page = doc.load_page(index)
                    text = page.get_text("text") or ""
                    text = self._normalize(text)
                    table_text = self._extract_tables(page)
                    if table_text:
                        text = f"{text}\n{table_text}".strip() if text else table_text

                    status = "Success" if len(text) >= 20 else ("Minimal text" if text else "No text found")
                    error = None if text else "No extractable text (OCR is not available in this release)"
                    pages.append({
                        "page_number": page_number,
                        "extracted_text": text or None,
                        "extraction_status": status,
                        "error_message": error,
                        "char_count": len(text),
                    })
                except Exception as exc:
                    pages.append({
                        "page_number": page_number,
                        "extracted_text": None,
                        "extraction_status": "Failed",
                        "error_message": f"Page extraction failed: {exc.__class__.__name__}: {exc}",
                        "char_count": 0,
                    })

            result["pages"] = pages
            result["is_scanned_only"] = not any(
                p["extracted_text"] for p in pages
            )
        return result

    @staticmethod
    def _normalize(text: str) -> str:
        lines = [line.rstrip() for line in text.splitlines()]
        cleaned: list[str] = []
        previous_blank = False
        for line in lines:
            if not line.strip():
                if not previous_blank and cleaned:
                    cleaned.append("")
                previous_blank = True
            else:
                cleaned.append(line)
                previous_blank = False
        return "\n".join(cleaned).strip()

    def _extract_tables(self, page: fitz.Page) -> str:
        try:
            finder = page.find_tables()
            tables = finder.tables
        except Exception as exc:
            logger.debug("Table detection unavailable on page: %s", type(exc).__name__)
            return ""

        parts: list[str] = []
        for table in tables:
            try:
                rows = table.extract()
            except Exception:
                continue
            if not rows:
                continue
            parts.append("[TABLE]")
            for row in rows:
                cells = [str(cell).replace("\n", " ") if cell is not None else "" for cell in row]
                parts.append(" | ".join(cells))
            parts.append("[/TABLE]")
        return "\n".join(parts)
