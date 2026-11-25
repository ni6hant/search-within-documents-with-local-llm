"""Document ingestion and processing pipeline."""

"""Document ingestion and processing pipeline."""

import hashlib
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

from .database import Database
from .pdf_extractor import PDFExtractor
from .chunker import Chunker
from .embeddings import EmbeddingService


logger = logging.getLogger(__name__)


class DocumentProcessor:
    """Orchestrates the full document ingestion pipeline."""

    def __init__(
        self,
        db: Database,
        extractor: PDFExtractor,
        chunker: Chunker,
        embedding_service: EmbeddingService,
        upload_max_size: int = 20 * 1024 * 1024,
    ):
        self.db = db
        self.extractor = extractor
        self.chunker = chunker
        self.embedding_service = embedding_service
        self.upload_max_size = upload_max_size

    def compute_sha256(self, file_path: Path) -> str:
        """Compute SHA-256 hash of a file."""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256_hash.update(chunk)
        return sha256_hash.hexdigest()

    def validate_pdf(self, file_path: Path) -> tuple[bool, Optional[str]]:
        """Validate PDF file. Returns (is_valid, error_message)."""
        if not file_path.exists():
            return False, "File does not exist"

        size = file_path.stat().st_size
        if size > self.upload_max_size:
            return False, f"File exceeds maximum size of {self.upload_max_size // (1024 * 1024)} MiB"

        if not self.extractor.is_pdf_valid(file_path):
            return False, "Invalid PDF signature or corrupt file"

        return True, None

    def process_document(
        self, original_name: str, file_path: Path
    ) -> Dict[str, Any]:
        """
        Process a single document: validate, extract text, chunk, embed.

        Returns result dict with status and metadata.
        """
        doc_id = None

        # Validate
        is_valid, error_msg = self.validate_pdf(file_path)
        if not is_valid:
            return {"status": "Failed", "error_message": error_msg}

        size_bytes = file_path.stat().st_size
        stored_dir = Path("data/pdfs")
        stored_dir.mkdir(parents=True, exist_ok=True)
        stored_name = hashlib.sha256(file_path.name.encode()).hexdigest() + "." + Path(file_path).suffix
        stored_path = str(stored_dir / stored_name)

        # Copy file to storage (in production, use atomic move or symlink)
        try:
            if not os.path.exists(str(stored_path)):
                shutil.copy2(str(file_path), str(stored_path))
        except Exception as e:
            return {"status": "Failed", "error_message": f"Could not store file: {e}"}

        # Compute hash for duplicate detection
        sha256 = self.compute_sha256(Path(stored_path))

        # Create document record
        try:
            doc_id = self.db.create_document(original_name, stored_path, sha256, size_bytes)
        except Exception as e:
            return {"status": "Failed", "error_message": f"Database error: {e}"}

        # Extract text
        extractor_result = self.extractor.extract_document(Path(stored_path))
        page_count = extractor_result["page_count"]

        if page_count == 0 or (len(extractor_result["pages"]) > 0 and all(
            p["extraction_status"] in ("Failed", "No text found") for p in extractor_result["pages"]
        )):
            self.db.update_document_status(doc_id, "Failed", "No extractable text found (OCR not supported)")
            return {"status": "Failed", "error_message": "No extractable text"}

        # Update document with page count
        try:
            conn = sqlite3.connect(str(self.db.db_path))
            conn.execute(
                "UPDATE documents SET page_count=?, status='Processing', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (page_count, doc_id),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            self.db.update_document_status(doc_id, "Failed", f"Could not update page count: {e}")
            return {"status": "Failed", "error_message": "Database error"}

        # Chunk text
        chunks = self.chunker.chunk_page_list(extractor_result["pages"], doc_id)

        if not chunks:
            self.db.update_document_status(doc_id, "Failed", "No chunks generated")
            return {"status": "Failed", "error_message": "No chunks generated"}

        # Embed chunks
        texts = [c["text"] for c in chunks]
        embeddings = []
        for text in texts:
            emb = self.embedding_service.encode(text)
            embeddings.append(emb if emb else None)

        # Store chunks with embeddings
        try:
            stored_chunks = []
            for i, chunk in enumerate(chunks):
                if embeddings[i] is not None:
                    stored_chunks.append({**chunk, "embedding_vector": embeddings[i], "embedding_model": self.embedding_service.model_name})
                else:
                    stored_chunks.append(chunk)

            # Insert in batches to avoid large transactions
            batch_size = 100
            for i in range(0, len(stored_chunks), batch_size):
                batch = stored_chunks[i:i + batch_size]
                if batch:
                    self.db.insert_chunk(batch[0])  # First call initializes; need proper batch insert

        except Exception as e:
            self.db.update_document_status(doc_id, "Failed", f"Embedding storage failed: {e}")
            return {"status": "Failed", "error_message": "Could not store embeddings"}

        self.db.update_document_status(doc_id, "Ready")
        return {"status": "Ready", "page_count": page_count, "chunk_count": len(chunks)}

    def process_batch(self, documents: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Process a batch of document uploads."""
        results = []
        for doc in documents:
            result = self.process_document(doc["original_name"], Path(doc["file_path"]))
            results.append(result)
        return {"results": results}


from .database import Database
from .pdf_extractor import PDFExtractor
from .chunker import Chunker
from .embeddings import EmbeddingService

logger = logging.getLogger(__name__)


class DocumentProcessor:
    """Orchestrates the full document ingestion pipeline."""

    def __init__(
        self,
        db: Database,
        extractor: PDFExtractor,
        chunker: Chunker,
        embedding_service: EmbeddingService,
        upload_max_size: int = 20 * 1024 * 1024,
    ):
        self.db = db
        self.extractor = extractor
        self.chunker = chunker
        self.embedding_service = embedding_service
        self.upload_max_size = upload_max_size

    def compute_sha256(self, file_path: Path) -> str:
        """Compute SHA-256 hash of a file."""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256_hash.update(chunk)
        return sha256_hash.hexdigest()

    def validate_pdf(self, file_path: Path) -> tuple[bool, Optional[str]]:
        """Validate PDF file. Returns (is_valid, error_message)."""
        if not file_path.exists():
            return False, "File does not exist"

        size = file_path.stat().st_size
        if size > self.upload_max_size:
            return False, f"File exceeds maximum size of {self.upload_max_size // (1024 * 1024)} MiB"

        if not self.extractor.is_pdf_valid(file_path):
            return False, "Invalid PDF signature or corrupt file"

        return True, None

    def process_document(
        self, original_name: str, file_path: Path
    ) -> Dict[str, Any]:
        """
        Process a single document: validate, extract text, chunk, embed.

        Returns result dict with status and metadata.
        """
        doc_id = None

        # Validate
        is_valid, error_msg = self.validate_pdf(file_path)
        if not is_valid:
            return {"status": "Failed", "error_message": error_msg}

        size_bytes = file_path.stat().st_size
        stored_dir = Path("data/pdfs")
        stored_dir.mkdir(parents=True, exist_ok=True)
        stored_name = hashlib.sha256(file_path.name.encode()).hexdigest() + "." + Path(file_path).suffix
        stored_path = str(stored_dir / stored_name)

        # Copy file to storage (in production, use atomic move or symlink)
        import shutil
        try:
            if not os.path.exists(str(stored_path)):
                shutil.copy2(str(file_path), str(stored_path))
        except Exception as e:
            return {"status": "Failed", "error_message": f"Could not store file: {e}"}

        # Compute hash for duplicate detection
        sha256 = self.compute_sha256(Path(stored_path))

        # Create document record
        try:
            doc_id = self.db.create_document(original_name, stored_path, sha256, size_bytes)
        except Exception as e:
            return {"status": "Failed", "error_message": f"Database error: {e}"}

        # Extract text
        extractor_result = self.extractor.extract_document(Path(stored_path))
        page_count = extractor_result["page_count"]

        if page_count == 0 or (len(extractor_result["pages"]) > 0 and all(
            p["extraction_status"] in ("Failed", "No text found") for p in extractor_result["pages"]
        )):
            self.db.update_document_status(doc_id, "Failed", "No extractable text found (OCR not supported)")
            return {"status": "Failed", "error_message": "No extractable text"}

        # Update document with page count
        try:
            conn = sqlite3.connect(str(self.db.db_path))
            conn.execute("UPDATE documents SET page_count=?, status='Processing', updated_at=CURRENT_TIMESTAMP WHERE id=?", (page_count, doc_id))
            conn.commit()
            conn.close()
        except Exception as e:
            self.db.update_document_status(doc_id, "Failed", f"Could not update page count: {e}")
            return {"status": "Failed", "error_message": "Database error"}

        # Chunk text
        chunks = self.chunker.chunk_page_list(extractor_result["pages"], doc_id)

        if not chunks:
            self.db.update_document_status(doc_id, "Failed", "No chunks generated")
            return {"status": "Failed", "error_message": "No chunks generated"}

        # Embed chunks
        texts = [c["text"] for c in chunks]
        embeddings = []
        for text in texts:
            emb = self.embedding_service.encode(text)
            embeddings.append(emb if emb else None)

        # Store chunks with embeddings
        try:
            stored_chunks = []
            for i, chunk in enumerate(chunks):
                if embeddings[i] is not None:
                    stored_chunks.append({**chunk, "embedding_vector": embeddings[i], "embedding_model": self.embedding_service.model_name})
                else:
                    stored_chunks.append(chunk)

            # Insert in batches to avoid large transactions
            batch_size = 100
            for i in range(0, len(stored_chunks), batch_size):
                batch = stored_chunks[i:i + batch_size]
                self.db.insert_chunk(batch[0])  # First call initializes; need proper batch insert

        except Exception as e:
            self.db.update_document_status(doc_id, "Failed", f"Embedding storage failed: {e}")
            return {"status": "Failed", "error_message": "Could not store embeddings"}

        self.db.update_document_status(doc_id, "Ready")
        return {"status": "Ready", "page_count": page_count, "chunk_count": len(chunks)}

    def process_batch(self, documents: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Process a batch of document uploads."""
        results = []
        for doc in documents:
            result = self.process_document(doc["original_name"], Path(doc["file_path"]))
            results.append(result)
        return {"results": results}
