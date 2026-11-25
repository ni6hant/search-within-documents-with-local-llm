"""Hybrid lexical and semantic retrieval bounded to Ready documents."""

import logging
from typing import Any

import numpy as np

from .database import Database
from .embeddings import EmbeddingService

logger = logging.getLogger(__name__)


class RetrievalService:
    """Fuse FTS5 lexical matches with cosine similarity over persisted vectors."""

    def __init__(self, db: Database, embedder: EmbeddingService, top_k: int = 6,
                 context_budget_chars: int = 9000):
        self.db = db
        self.embedder = embedder
        self.top_k = top_k
        self.context_budget_chars = context_budget_chars

    def retrieve(self, query: str, document_ids: list[int] | None = None) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []

        ready_ids = {int(d["id"]) for d in self.db.list_ready_documents()}
        if document_ids is not None:
            ready_ids &= {int(d) for d in document_ids}
        if not ready_ids:
            return []

        allowed = sorted(ready_ids)
        chunks = self.db.list_chunks(allowed)
        if not chunks:
            return []

        lexical = self.db.search_fts(query, limit=self.top_k * 4)
        lexical_ids = [int(r["chunk_id"]) for r in lexical]
        lexical_rank = {cid: rank + 1 for rank, cid in enumerate(lexical_ids)}

        query_vector = np.asarray(self.embedder.encode(query), dtype=np.float32)
        semantic_scores: dict[int, float] = {}
        for chunk in chunks:
            if not chunk.get("embedding"):
                continue
            vector = EmbeddingService.from_blob(chunk["embedding"])
            if vector.shape != query_vector.shape:
                continue
            denom = float(np.linalg.norm(vector) * np.linalg.norm(query_vector))
            semantic_scores[int(chunk["id"])] = (
                float(np.dot(vector, query_vector) / denom) if denom > 0 else 0.0
            )
        semantic_order = sorted(semantic_scores, key=lambda cid: -semantic_scores[cid])
        semantic_rank = {cid: rank + 1 for rank, cid in enumerate(semantic_order)}

        fused: dict[int, float] = {}
        for chunk in chunks:
            cid = int(chunk["id"])
            rrf = 0.0
            if cid in lexical_rank:
                rrf += 1.0 / (60 + lexical_rank[cid])
            if cid in semantic_rank:
                rrf += 1.0 / (60 + semantic_rank[cid])
            if rrf > 0:
                fused[cid] = rrf

        ranked_ids = sorted(fused, key=lambda cid: -fused[cid])[:self.top_k]
        by_id = {int(c["id"]): c for c in chunks}

        evidence: list[dict[str, Any]] = []
        for cid in ranked_ids:
            chunk = by_id[cid]
            if evidence and self._is_near_duplicate(evidence[-1]["text"], chunk["text"]):
                continue
            evidence.append({
                "source_id": f"S{len(evidence) + 1}",
                "chunk_id": cid,
                "document_id": int(chunk["document_id"]),
                "original_name": chunk["original_name"],
                "page_number": int(chunk["page_number"]),
                "text": chunk["text"],
                "rrf_score": fused[cid],
                "semantic_score": semantic_scores.get(cid),
                "lexical_rank": lexical_rank.get(cid),
            })

        return self._apply_budget(evidence)

    def lexical_only(self, query: str, document_ids: list[int] | None = None) -> list[dict[str, Any]]:
        allowed = None
        if document_ids is not None:
            allowed = sorted({int(d) for d in document_ids} & {
                int(d["id"]) for d in self.db.list_ready_documents()
            })
        chunks = self.db.list_chunks(allowed)
        by_id = {int(c["id"]): c for c in chunks}
        results: list[dict[str, Any]] = []
        for hit in self.db.search_fts(query, limit=self.top_k * 2):
            chunk = by_id.get(int(hit["chunk_id"]))
            if chunk:
                results.append(chunk)
            if len(results) >= self.top_k:
                break
        return results

    @staticmethod
    def _is_near_duplicate(first: str, second: str) -> bool:
        a = set(first.lower().split())
        b = set(second.lower().split())
        if not a or not b:
            return False
        return len(a & b) / len(a | b) > 0.9

    def _apply_budget(self, evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = []
        total = 0
        for item in evidence:
            cost = len(item["text"]) + 200
            if kept and total + cost > self.context_budget_chars:
                break
            kept.append(item)
            total += cost
        return kept
