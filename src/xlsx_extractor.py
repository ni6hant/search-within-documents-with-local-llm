"""XLSX text extraction using only the standard library (zipfile + XML)."""

import logging
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"m": MAIN_NS, "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


class XlsxExtractor:
    """Extract readable text from an .xlsx file, one page per sheet."""

    def is_valid(self, path: Path) -> bool:
        try:
            with zipfile.ZipFile(path) as archive:
                return "xl/workbook.xml" in archive.namelist()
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
            result["error_message"] = "Invalid XLSX: not a ZIP or missing workbook.xml"
            return result

        try:
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
                workbook_xml = archive.read("xl/workbook.xml")
                rels_xml = archive.read("xl/_rels/workbook.xml.rels") if "xl/_rels/workbook.xml.rels" in names else None
                shared_strings = self._read_shared_strings(archive, names)
                sheet_targets = self._sheet_targets(workbook_xml, rels_xml)
                pages = []
                for index, (name, target) in enumerate(sheet_targets, start=1):
                    text = self._read_sheet(archive, target, shared_strings, names)
                    status = "Success" if text.strip() else "No text found"
                    error = None if text.strip() else "Sheet has no extractable text"
                    pages.append({
                        "page_number": index,
                        "extracted_text": text.strip() or None,
                        "extraction_status": status,
                        "error_message": error,
                        "char_count": len(text),
                        "sheet_name": name,
                    })
        except (zipfile.BadZipFile, OSError, KeyError, ET.ParseError) as exc:
            result["error_message"] = f"Cannot read XLSX: {type(exc).__name__}: {exc}"
            return result

        if not pages or not any(p["extracted_text"] for p in pages):
            result["is_scanned_only"] = True
            result["error_message"] = "No extractable text in XLSX"
            return result

        result["page_count"] = len(pages)
        result["pages"] = pages
        return result

    def _read_shared_strings(self, archive, names) -> list[str]:
        if "xl/sharedStrings.xml" not in names:
            return []
        try:
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        except ET.ParseError:
            return []
        strings = []
        for si in root.findall(f"{{{MAIN_NS}}}si"):
            text = "".join(t.text or "" for t in si.iter(f"{{{MAIN_NS}}}t"))
            strings.append(text)
        return strings

    def _sheet_targets(self, workbook_xml, rels_xml) -> list[tuple[str, str]]:
        root = ET.fromstring(workbook_xml)
        rel_map: dict[str, str] = {}
        if rels_xml is not None:
            rroot = ET.fromstring(rels_xml)
            for rel in rroot:
                rid = rel.get("Id")
                target = rel.get("Target")
                if rid and target:
                    rel_map[rid] = target
        sheets = []
        for sheet in root.find(f"{{{MAIN_NS}}}sheets") or []:
            name = sheet.get("name", f"Sheet{len(sheets)+1}")
            rid = sheet.get(f"{{{REL_NS}}}id") or sheet.get("r:id")
            target = rel_map.get(rid, "")
            if not target:
                target = f"worksheets/sheet{len(sheets)+1}.xml"
            if not target.startswith("xl/"):
                target = "xl/" + target.lstrip("/")
            sheets.append((name, target))
        if not sheets:
            sheets = [("Sheet1", "xl/worksheets/sheet1.xml")]
        return sheets

    def _read_sheet(self, archive, target, shared_strings, names) -> str:
        if target not in names:
            # try common variants
            for candidate in (target, target.replace("xl/", ""), "xl/worksheets/" + target.split("/")[-1]):
                if candidate in names:
                    target = candidate
                    break
        if target not in names:
            return ""
        try:
            root = ET.fromstring(archive.read(target))
        except (ET.ParseError, KeyError):
            return ""
        sheet_data = root.find(f"{{{MAIN_NS}}}sheetData")
        if sheet_data is None:
            return ""
        rows_out: list[str] = []
        for row in sheet_data.findall(f"{{{MAIN_NS}}}row"):
            cells: list[str] = []
            for c in row.findall(f"{{{MAIN_NS}}}c"):
                cell_type = c.get("t", "n")
                v = c.find(f"{{{MAIN_NS}}}v")
                value = v.text if v is not None and v.text is not None else ""
                if cell_type == "s":
                    try:
                        value = shared_strings[int(value)]
                    except (ValueError, IndexError):
                        pass
                elif cell_type == "str":
                    pass
                elif cell_type == "b":
                    value = "TRUE" if value == "1" else "FALSE"
                cells.append(value.strip())
            # pad trailing empties trimmed
            while cells and cells[-1] == "":
                cells.pop()
            if cells:
                rows_out.append(" | ".join(cells))
        # Prepend sheet name as a header line
        return "\n".join(rows_out)

    def get_page_count(self, path: Path) -> int:
        if not self.is_valid(path):
            return 0
        try:
            with zipfile.ZipFile(path) as archive:
                wb = ET.fromstring(archive.read("xl/workbook.xml"))
                sheets = wb.find(f"{{{MAIN_NS}}}sheets")
                return len(list(sheets)) if sheets is not None else 1
        except Exception:
            return 1
