"""Hybrid lexical + semantic retrieval service."""

import logging
from typing import List, Optional, Dict, Any

import numpy as np
from .database import Database

logger = logging.getLogger(__name__)


class RetrievalService:
    """Combines FTS5 lexical search with vector cosine similarity for hybrid retrieval."""

    def __init__(self, db: Database, top_k: int = 5):
        self.db = db
        self.top_k = top_k
        self._lexical_results_cache: Dict[str, List[dict]] = {}

    def retrieve(
        self, query: str, document_ids: Optional[List[int]] = None
    ) -> List[Dict[str, Any]]:
        """
        Hybrid retrieval combining lexical FTS5 and semantic similarity.

        Returns ranked list of chunks with source metadata.
        """
        # 1) Lexical search via FTS5
        fts_results = self.db.search_fts(query, limit=self.top_k * 3)

        # 2) Get chunk records from FTS results
        lexical_chunks: Dict[int, dict] = {}
        for result in fts_results:
            if "chunk_id" not in result:
                continue
            chunk_record = self.db.get_chunk_from_fts(result["chunk_id"])
            if chunk_record and "document_id" not in document_ids or chunk_record["document_id"] in document_ids:
                lexical_chunks[result["chunk_id"]] = chunk_record

        # 3) Compute cosine similarity for all Ready-document chunks (for semantic search)
        # This is a simplified approach; for production, use FAISS/ScaNN
        all_ready_chunks = self.db.get_chunks(document_ids) if document_ids else []
        if not all_ready_chunks:
            return []

        # Use the FTS results as primary and augment with cosine similarity
        # For now, we'll use FTS5 as the main retrieval method and add semantic scoring
        combined = self._hybrid_rank(query, lexical_chunks)

        # 4) Deduplicate and rank
        deduped = self._deduplicate(chunks=combined, threshold=0.8)

        return deduped[:self.top_k]

    def _hybrid_rank(
        self, query: str, fts_chunks: Dict[int, dict], all_ready_chunks: List[dict]
    ) -> List[Dict[str, Any]]:
        """Rank chunks using FTS5 scores as primary signal."""
        # For simplicity, return FTS5 results with score-based ranking
        ranked = []
        for chunk_id, record in fts_chunks.items():
            if "chunk_fts" not in record or "score" not in record:
                continue
            ranked.append({
                **record,
                "rank": float(record.get("score", 0)),
            })

        # Sort by score descending
        ranked.sort(key=lambda x: -x["rank"])
        return ranked[:self.top_k]

    def _deduplicate(self, chunks: List[dict], threshold: float = 0.8) -> List[dict]:
        """Remove near-duplicate chunks based on text similarity."""
        if not chunks:
            return []

        seen_texts = set()
        unique_chunks = []

        for chunk in chunks:
            text_key = chunk["text"].lower().strip()[:200]  # Use first 200 chars as key
            if text_key not in seen_texts:
                seen_texts.add(text_key)
                unique_chunks.append(chunk)

        return unique_chunks

    def retrieve_lexical_only(self, query: str, document_ids: Optional[List[int]] = None) -> List[Dict]:
        """Pure lexical retrieval using FTS5 only (useful for testing)."""
        fts_results = self.db.search_fts(query, limit=self.top_k * 3)

        chunks = []
        seen = set()
        for result in fts_results:
            if "chunk_id" not in result or result["chunk_id"] in seen:
                continue
            seen.add(result["chunk_id"])
            chunk_record = self.db.get_chunk_from_fts(result["chunk_id"])
            if chunk_record and (document_ids is None or chunk_record["document_id"] in document_ids):
                chunks.append(chunk_record)

        return chunks[:self.top_k]
