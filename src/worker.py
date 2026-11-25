"""Background worker for document processing."""

import logging
from pathlib import Path
from typing import List, Dict, Any

from .database import Database
from .document_processor import DocumentProcessor

logger = logging.getLogger(__name__)


class Worker:
    """Bounded background worker that processes documents in a queue."""

    def __init__(self, processor: DocumentProcessor):
        self.processor = processor

    def process_document(self, document_id: int) -> Dict[str, Any]:
        """Process a single document ID and return the result."""
        doc = db.get_document(document_id)
        if not doc:
            raise ValueError(f"Document {document_id} not found")

        if doc["status"] != "Processing":
            logger.warning(f"Skipping document {document_id}: status={doc['status']}")
            return {"status": doc["status"]}

        # Find the stored file path
        stored_path = Path(doc["stored_path"])
        original_name = doc["original_name"]

        result = self.processor.process_document(original_name, stored_path)

        # Update document status in DB
        if result.get("status") == "Ready":
            db.update_document_status(document_id, "Ready", None)
        else:
            error_msg = result.get("error_message", "Unknown error")
            db.update_document_status(document_id, "Failed", error_msg)

        return result

    def process_batch(self, document_ids: List[int]) -> Dict[str, Any]:
        """Process multiple documents sequentially (bounded concurrency)."""
        results = []
        for doc_id in document_ids:
            try:
                result = self.process_document(doc_id)
                results.append({"document_id": doc_id, "result": result})
            except Exception as e:
                logger.error(f"Worker error processing document {doc_id}: {e}")
                db.update_document_status(doc_id, "Failed", str(e))
                results.append({"document_id": doc_id, "status": "Failed", "error_message": str(e)})

        return {"results": results}


# Module-level instance (initialized when needed)
worker = None

def get_worker() -> Worker:
    """Get or create the worker instance."""
    global worker
    if worker is None:
        from .database import Database as _Database
        from .pdf_extractor import PDFExtractor
        from .chunker import Chunker
        from .embeddings import EmbeddingService

        settings = get_settings()  # Need to import settings properly
        db = Database(settings.db_path)
        processor = DocumentProcessor(
            db=db,
            extractor=PDFExtractor(),
            chunker=Chunker(chunk_size_chars=settings.chunk_size_chars, chunk_overlap_chars=settings.chunk_overlap_chars),
            embedding_service=EmbeddingService(model_name=settings.embedding_model_name, device=settings.embedding_device),
            upload_max_size=settings.upload_max_file_size_bytes,
        )
        worker = Worker(processor)
    return worker
