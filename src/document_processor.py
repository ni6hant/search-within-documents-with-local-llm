"""Document ingestion pipeline with validation, indexing, and cancellation safety."""

import hashlib
import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from .chunker import Chunker
from .config import Settings
from .database import Database
from .embeddings import EmbeddingService
from .docx_extractor import DocxExtractor
from .pdf_extractor import EXTRACTOR_VERSION, PDFExtractor
from .xlsx_extractor import XlsxExtractor

logger = logging.getLogger(__name__)


class DocumentProcessor:
    """Validate and register uploads, then index them with page provenance."""

    def __init__(
        self,
        db: Database,
        extractor: PDFExtractor,
        chunker: Chunker,
        embedder: EmbeddingService,
        settings: Settings,
        docx_extractor: DocxExtractor | None = None,
        xlsx_extractor: XlsxExtractor | None = None,
    ):
        self.db = db
        self.extractor = extractor
        self.docx_extractor = docx_extractor or DocxExtractor()
        self.xlsx_extractor = xlsx_extractor or XlsxExtractor()
        self.chunker = chunker
        self.embedder = embedder
        self.settings = settings

    def _extractor_for(self, path: Path):
        suffix = path.suffix.lower()
        if suffix == ".docx":
            return self.docx_extractor
        if suffix == ".xlsx":
            return self.xlsx_extractor
        return self.extractor

    def validate(self, path: Path, original_name: str) -> tuple[bool, str | None]:
        suffix = Path(original_name).suffix.lower()
        if suffix not in (".pdf", ".docx", ".xlsx"):
            return False, "Only PDF, DOCX and XLSX files are supported (extension check)"
        if not path.exists() or not path.is_file():
            return False, "Uploaded file could not be read"
        size = path.stat().st_size
        if size == 0:
            return False, "File is empty"
        if self.settings.upload_max_file_size_bytes and size > self.settings.upload_max_file_size_bytes:
            limit = self.settings.upload_max_file_size_bytes // (1024 * 1024)
            return False, f"File is {size} bytes; limit is {limit} MiB"
        extractor = self._extractor_for(path)
        if suffix == ".pdf":
            if not extractor.is_pdf_valid(path):
                return False, "Invalid PDF signature: file is not a PDF"
            if extractor.get_page_count(path) == 0:
                return False, "PDF could not be parsed or contains no pages"
        else:
            if not extractor.is_valid(path):
                if suffix == ".docx":
                    return False, "Invalid DOCX: not a valid Word document"
                return False, "Invalid XLSX: not a valid Excel workbook"
        return True, None

    @staticmethod
    def sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def prepare(self, source: Path, original_name: str) -> dict[str, Any]:
        """Validate and register a file. Returns a per-file status record."""
        valid, error = self.validate(source, original_name)
        if not valid:
            logger.warning("Rejected %s: %s", original_name, error)
            return {"status": "Failed", "original_name": original_name, "error": error}

        digest = self.sha256(source)
        existing = self.db.find_document_by_hash(digest)
        if existing:
            return {
                "status": "Duplicate",
                "document_id": existing["id"],
                "original_name": original_name,
                "error": "Already indexed (identical content hash)",
            }

        suffix = Path(original_name).suffix.lower() or ".pdf"
        safe_name = f"{uuid.uuid4().hex}{suffix}"
        stored = self.settings.data_dir / safe_name
        try:
            self.settings.data_dir.mkdir(parents=True, exist_ok=True)
            with open(source, "rb") as src, open(stored, "wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
        except OSError as exc:
            return {
                "status": "Failed", "original_name": original_name,
                "error": f"Could not store file: {type(exc).__name__}",
            }

        document_id = self.db.create_document(
            original_name, str(stored), digest, stored.stat().st_size
        )
        job_id = self.db.create_job(document_id)
        self.db.update_job(job_id, "Processing")
        return {
            "status": "Processing",
            "document_id": document_id,
            "job_id": job_id,
            "original_name": original_name,
            "size_bytes": stored.stat().st_size,
        }

    def index_document(self, document_id: int) -> dict[str, Any]:
        """Extract, chunk, embed, and persist. Never raises for per-document failures."""
        started = time.perf_counter()
        doc = self.db.get_document(document_id)
        if not doc or doc["status"] != "Processing":
            return {"status": "Skipped", "document_id": document_id}

        stored_path = Path(doc["stored_path"])
        original_name = doc["original_name"]
        try:
            result = self._index(document_id, stored_path, original_name)
        except Exception as exc:
            logger.exception("Indexing failed for document %s", document_id)
            result = {"status": "Failed", "error": f"{type(exc).__name__}: {exc}"}

        jobs = self.db.list_jobs()
        job_id = next(
            (j["id"] for j in jobs if j["document_id"] == document_id), None
        )
        if job_id is not None:
            if result["status"] == "Ready":
                self.db.update_job(job_id, "Ready")
            else:
                self.db.update_job(job_id, "Failed", result.get("error"))

        elapsed = time.perf_counter() - started
        logger.info(
            "Document %s (%s): status=%s pages=%s chunks=%s elapsed=%.2fs",
            document_id, original_name, result["status"],
            result.get("page_count", 0), result.get("chunk_count", 0), elapsed,
        )
        result.update({
            "document_id": document_id,
            "original_name": original_name,
            "elapsed_seconds": round(elapsed, 3),
        })
        return result

    def _index(
        self, document_id: int, stored_path: Path, original_name: str
    ) -> dict[str, Any]:
        extractor = self._extractor_for(stored_path)
        extraction = extractor.extract_document(stored_path)
        if extraction.get("error_message"):
            return {"status": "Failed", "error": extraction["error_message"]}
        if extraction["is_encrypted"]:
            return {"status": "Failed", "error": "PDF is encrypted or password protected"}
        if extraction["is_scanned_only"]:
            return {
                "status": "Failed",
                "error": "No extractable text found. OCR is not included in this release.",
            }

        for page in extraction["pages"]:
            page["page_id"] = self.db.insert_page(
                document_id,
                page["page_number"],
                page["extracted_text"],
                page["extraction_status"],
                page["error_message"],
            )

        chunks = self.chunker.chunk_page_list(extraction["pages"], document_id, original_name)
        if not chunks:
            return {"status": "Failed", "error": "No text chunks could be generated"}

        vectors = self.embedder.encode_batch([c["text"] for c in chunks])
        if not vectors or len(vectors) != len(chunks):
            return {
                "status": "Failed",
                "error": "Embedding model unavailable; original PDF was retained",
            }
        for chunk, vector in zip(chunks, vectors):
            chunk["embedding"] = vector
            chunk["embedding_model"] = self.embedder.model_name

        if not self._still_active(document_id):
            return {"status": "Cancelled", "error": "Document deleted during processing"}

        self.db.insert_chunks(chunks)
        if not self._still_active(document_id):
            self.db.delete_document(document_id)
            return {"status": "Cancelled", "error": "Document deleted during processing"}

        self.db.set_embedding_model(document_id, self.embedder.model_name)
        self.db.update_document_status(
            document_id, "Ready", page_count=extraction["page_count"]
        )
        return {
            "status": "Ready",
            "page_count": extraction["page_count"],
            "chunk_count": len(chunks),
            "extractor_version": EXTRACTOR_VERSION,
        }

    def _still_active(self, document_id: int) -> bool:
        doc = self.db.get_document(document_id)
        return bool(doc and doc["status"] == "Processing")
