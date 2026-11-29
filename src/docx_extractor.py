"""DOCX text extraction using only the standard library (zipfile + XML)."""

import logging
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}


class DocxExtractor:
    """Extract readable text from a .docx file in document order."""

    def is_valid(self, path: Path) -> bool:
        try:
            with zipfile.ZipFile(path) as archive:
                return "word/document.xml" in archive.namelist()
        except (zipfile.BadZipFile, OSError):
            return False

    def extract_document(self, path: Path) -> dict[str, Any]:
        result = {
            "page_count": 0,
            "pages": [],
            "is_encrypted": False,
            "is_scanned_only": False,
            "error_message": None,
        }
        if not self.is_valid(path):
            result["error_message"] = "Invalid DOCX: not a ZIP or missing document.xml"
            return result

        try:
            with zipfile.ZipFile(path) as archive:
                xml_bytes = archive.read("word/document.xml")
        except (KeyError, zipfile.BadZipFile, OSError) as exc:
            result["error_message"] = f"Cannot read document.xml: {type(exc).__name__}"
            return result

        try:
            root = ET.fromstring(xml_bytes)
        except ET.ParseError as exc:
            result["error_message"] = f"Malformed document.xml: {exc}"
            return result

        body = root.find("w:body", NS)
        if body is None:
            result["error_message"] = "DOCX has no document body"
            return result

        text = self._extract_body(body)
        if not text.strip():
            result["is_scanned_only"] = True
            result["error_message"] = "No extractable text in DOCX"
            return result

        result["page_count"] = 1
        result["pages"] = [{
            "page_number": 1,
            "extracted_text": text,
            "extraction_status": "Success",
            "error_message": None,
            "char_count": len(text),
        }]
        return result

    def _extract_body(self, body: ET.Element) -> str:
        parts: list[str] = []
        for child in body:
            tag = child.tag.split("}")[-1]
            if tag == "p":
                paragraph = self._paragraph_text(child)
                if paragraph.strip():
                    parts.append(paragraph)
            elif tag == "tbl":
                table = self._table_text(child)
                if table.strip():
                    parts.append(table)
        return "\n\n".join(parts).strip()

    def _paragraph_text(self, paragraph: ET.Element) -> str:
        runs = []
        for node in paragraph.iter(f"{{{W_NS}}}t"):
            if node.text:
                runs.append(node.text)
        return "".join(runs)

    def _table_text(self, table: ET.Element) -> str:
        rows: list[str] = []
        for tr in table.findall("w:tr", NS):
            cells: list[str] = []
            for tc in tr.findall("w:tc", NS):
                cell_paragraphs = []
                for p in tc.findall("w:p", NS):
                    cell_paragraphs.append(self._paragraph_text(p))
                cells.append(" ".join(cell_paragraphs).strip())
            rows.append(" | ".join(cells))
        return "[TABLE]\n" + "\n".join(rows) + "\n[/TABLE]"

    def get_page_count(self, path: Path) -> int:
        return 1 if self.is_valid(path) else 0
