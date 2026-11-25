"""Shared pytest fixtures with isolated temporary storage."""

import pytest

from src.chunker import Chunker
from src.config import Settings
from src.database import Database
from src.document_processor import DocumentProcessor
from src.embeddings import EmbeddingService
from src.pdf_extractor import PDFExtractor


@pytest.fixture
def settings(tmp_path):
    configured = Settings(
        data_dir=tmp_path / "pdfs",
        db_path=tmp_path / "db" / "app.db",
        logs_dir=tmp_path / "logs",
    )
    configured.ensure_directories()
    return configured


@pytest.fixture
def db(settings):
    return Database(settings.db_path)


@pytest.fixture
def embedder():
    return EmbeddingService(model_name="hashed-lexical-v1", dimensions=384)


@pytest.fixture
def processor(db, settings, embedder):
    return DocumentProcessor(
        db,
        PDFExtractor(),
        Chunker(settings.chunk_size_chars, settings.chunk_overlap_chars),
        embedder,
        settings,
    )


@pytest.fixture
def make_pdf(tmp_path):
    import pymupdf

    def factory(name: str, pages: list[str]) -> Path:
        path = tmp_path / name
        doc = pymupdf.open()
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
        doc.save(str(path))
        doc.close()
        return path

    return factory


def index_document(db, processor, source, name):
    prepared = processor.prepare(source, name)
    assert prepared["status"] == "Processing", prepared
    result = processor.index_document(prepared["document_id"])
    return prepared, result
