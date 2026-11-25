"""Page-aware chunking that never crosses physical page boundaries."""

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


class Chunker:
    """Split each page into overlapping, provenance-preserving chunks."""

    def __init__(self, chunk_size_chars: int = 900, chunk_overlap_chars: int = 150):
        self.chunk_size = max(200, int(chunk_size_chars))
        self.overlap = max(0, min(int(chunk_overlap_chars), self.chunk_size - 1))

    def chunk_page_text(
        self,
        text: str,
        page_number: int,
        document_id: int,
        page_id: int,
        original_name: str,
    ) -> list[dict[str, Any]]:
        if not text or not text.strip():
            return []

        text = text.strip()
        if len(text) <= self.chunk_size:
            return [self._make_chunk(
                text, 0, len(text), page_number, document_id, page_id, original_name, 0
            )]

        chunks: list[dict[str, Any]] = []
        step = self.chunk_size - self.overlap
        start = 0
        index = 0
        while start < len(text):
            end = min(start + self.chunk_size, len(text))
            if end < len(text):
                boundary = self._find_boundary(text, start, end)
                if boundary > start + self.chunk_size // 2:
                    end = boundary
            piece = text[start:end].strip()
            if piece:
                chunks.append(self._make_chunk(
                    piece, start, end, page_number, document_id, page_id,
                    original_name, index,
                ))
                index += 1
            if end >= len(text):
                break
            start = max(end - self.overlap, start + 1)
        return chunks

    def chunk_page_list(
        self, pages: list[dict[str, Any]], document_id: int, original_name: str
    ) -> list[dict[str, Any]]:
        chunks: list[dict[str, Any]] = []
        for page in pages:
            text = page.get("extracted_text")
            if not text:
                continue
            chunks.extend(self.chunk_page_text(
                text=text,
                page_number=int(page["page_number"]),
                document_id=document_id,
                page_id=int(page.get("page_id", 0)),
                original_name=original_name,
            ))
        return chunks

    @staticmethod
    def _find_boundary(text: str, start: int, end: int) -> int:
        window = text[start:end]
        matches = list(re.finditer(r"[.!?\n]", window))
        if not matches:
            return end
        return start + matches[-1].end()

    @staticmethod
    def _make_chunk(
        text: str,
        char_start: int,
        char_end: int,
        page_number: int,
        document_id: int,
        page_id: int,
        original_name: str,
        chunk_index: int,
    ) -> dict[str, Any]:
        return {
            "document_id": document_id,
            "page_id": page_id,
            "page_number": page_number,
            "chunk_index": chunk_index,
            "original_name": original_name,
            "text": text,
            "char_start": char_start,
            "char_end": char_end,
        }
