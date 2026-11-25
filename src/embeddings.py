"""Local CPU embedding service with an offline deterministic fallback."""

import hashlib
import logging
import math
import re
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Produce normalized vectors for chunks.

    If fastembed is installed and a neural model is configured, it is used.
    Otherwise a deterministic hashed lexical embedding keeps indexing fully
    offline. The fallback is disclosed in diagnostics and is not a neural model.
    """

    def __init__(
        self,
        model_name: str = "hashed-lexical-v1",
        dimensions: int = 384,
        batch_size: int = 32,
        device: str = "cpu",
    ):
        self.model_name = model_name
        self.dimensions = int(dimensions)
        self.batch_size = int(batch_size)
        self.device = device
        self._model: Any = None
        self._is_neural = False

        if not model_name.startswith("hashed"):
            try:
                from fastembed import TextEmbedding

                self._model = TextEmbedding(model_name=model_name)
                self._is_neural = True
                logger.info("Loaded neural embedding model %s", model_name)
            except Exception as exc:
                logger.warning(
                    "Neural embedding model %s unavailable (%s); using offline fallback",
                    model_name, type(exc).__name__,
                )
                self._model = None

    @property
    def is_available(self) -> bool:
        return True

    @property
    def is_neural(self) -> bool:
        return self._is_neural

    def encode(self, text: str) -> list[float]:
        if self._model is not None:
            try:
                vector = next(iter(self._model.embed([text])))
                return self._normalize(np.asarray(vector, dtype=np.float32)).tolist()
            except Exception as exc:
                logger.warning("Neural embedding failed (%s); using fallback", type(exc).__name__)
        return self._hashed_embedding(text)

    def encode_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.encode(text) for text in texts]

    def to_blob(self, vector: list[float]) -> bytes:
        return np.asarray(vector, dtype=np.float32).tobytes()

    @staticmethod
    def from_blob(blob: bytes) -> np.ndarray:
        return np.frombuffer(blob, dtype=np.float32)

    def _normalize(self, vector: np.ndarray) -> np.ndarray:
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm > 0 else vector

    def _hashed_embedding(self, text: str) -> list[float]:
        vector = np.zeros(self.dimensions, dtype=np.float32)
        tokens = re.findall(r"[a-z0-9]+", text.lower())
        if not tokens:
            return vector.tolist()

        features = list(tokens)
        features.extend(f"{a}_{b}" for a, b in zip(tokens, tokens[1:]))
        for token in tokens:
            if len(token) > 3:
                features.extend(token[i:i + 3] for i in range(len(token) - 2))

        from collections import Counter

        counts = Counter(features)
        for feature, count in counts.items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[bucket] += sign * (1.0 + math.log1p(count))

        return self._normalize(vector).tolist()
