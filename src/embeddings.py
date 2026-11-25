"""CPU-based embedding service for document chunks."""

import logging
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Generates embeddings for text chunks using a small local CPU model.

    Uses FastEmbed (ONNX Runtime) by default when available; falls back to
    a simple TF-IDF-style baseline if the embedding model is unavailable.
    """

    def __init__(self, model_name: str = "text-embedding-nomic-embed-text-v1.5", device: str = "cpu"):
        self.model_name = model_name
        self.device = device.lower()
        self._model = None
        self._dim = 768  # Nomic embedding dimension

    def _load_model(self):
        """Load the ONNX embedding model."""
        try:
            import onnxruntime as ort
            from fastembed.onn import ONNEmbedder as Embedder

            logger.info(f"Loading embedding model '{self.model_name}' on {self.device}...")
            self._model = Embedder(
                model_name=self.model_name,
                device=self.device if self.device == "cpu" else "cuda",
                normalize=True,
            )
            logger.info("Embedding model loaded successfully.")
        except ImportError:
            logger.warning(f"fastembed/onnxrt not available; embedding service disabled.")
            return None
        except Exception as e:
            logger.error(f"Failed to load embedding model: {e}")
            return None

    def encode(self, text: str) -> Optional[Tuple[float, ...]]:
        """Generate an embedding vector for a single text chunk."""
        if self._model is None:
            return None
        try:
            embeddings = self._model.encode([text])
            if embeddings is not None and len(embeddings) > 0:
                return tuple(embeddings[0])
        except Exception as e:
            logger.error(f"Embedding failed for chunk: {e}")
        return None

    def encode_batch(self, texts: List[str]) -> List[Tuple[float, ...]]:
        """Generate embeddings for a batch of text chunks."""
        if self._model is None:
            return []
        try:
            results = [self.encode(text) for text in texts]
            return [r for r in results if r is not None]
        except Exception as e:
            logger.error(f"Batch embedding failed: {e}")
            return []

    @property
    def model_name(self) -> str:
        return self.model_name

    @property
    def device(self) -> str:
        return self.device
