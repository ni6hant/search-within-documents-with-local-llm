"""Page-aware chunking for PDF text."""

import logging
from typing import List, Optional

logger = logging.getLogger(__name__)


class Chunker:
    """
    Splits extracted page text into overlapping chunks without crossing page boundaries.

    By default, each page is a single chunk to preserve source provenance.
    For very long pages, the text can be split further with configurable overlap.
    """

    def __init__(self, chunk_size_chars: int = 500, chunk_overlap_chars: int = 100):
        self.chunk_size = chunk_size_chars
        self.overlap = chunk_overlap_chars

    def chunk_page_text(
        self, page_number: int, text: str, document_id: int, page_id: int
    ) -> List[dict]:
        """
        Split page text into chunks that respect boundaries.

        Returns list of dicts with:
            - document_id, page_id, page_number
            - chunk_index (0-based within the page)
            - text: the actual chunk content
            - char_start, char_end: byte offsets in original page_text
        """
        if not text or not text.strip():
            return []

        # Strategy: use each page as one chunk by default.
        # For very long pages (>10K chars), split into overlapping chunks.
        max_page_length = 10_000

        if len(text) <= max_page_length:
            return [self._make_chunk(
                document_id=document_id,
                page_id=page_id,
                page_number=page_number,
                chunk_index=0,
                text=text.strip(),
            )]

        # Split into overlapping chunks for very long pages
        chunks = []
        step = self.chunk_size - self.overlap

        for start in range(0, len(text), step):
            end = min(start + self.chunk_size, len(text))
            chunk_text = text[start:end].strip()

            if not chunk_text:
                continue

            chunks.append(self._make_chunk(
                document_id=document_id,
                page_id=page_id,
                page_number=page_number,
                chunk_index=len(chunks),
                text=chunk_text,
                char_start=start,
                char_end=end,
            ))

        return chunks

    def _make_chunk(
        self,
        document_id: int,
        page_id: int,
        page_number: int,
        chunk_index: int,
        text: str,
        char_start: Optional[int] = None,
        char_end: Optional[int] = None,
    ) -> dict:
        """Create a single chunk record."""
        return {
            "document_id": document_id,
            "page_id": page_id,
            "page_number": page_number,
            "chunk_index": chunk_index,
            "text": text,
            "char_start": char_start if char_start is not None else 0,
            "char_end": char_end if char_end is not None else len(text),
        }

    def chunk_page_list(
        self,
        pages: list[dict],
        document_id: int,
    ) -> List[dict]:
        """
        Chunk all pages of a document.

        Args:
            pages: list of dicts with 'page_number' and optionally 'extracted_text'
            document_id: the parent document ID

        Returns:
            List of chunk records ready for database insertion.
        """
        chunks = []
        page_ids = {}  # page_number -> page_id (generated sequentially)

        for idx, page in enumerate(pages):
            if "page_number" not in page or not page.get("extracted_text"):
                continue

            page_num = page["page_number"]
            text = page["extracted_text"].strip()

            # Generate a stable page_id from page number (for this document)
            page_ids[page_num] = idx + 1

            chunks.extend(self.chunk_page_text(
                page_number=page_num,
                text=text,
                document_id=document_id,
                page_id=page_ids[page_num],
            ))

        return chunks
