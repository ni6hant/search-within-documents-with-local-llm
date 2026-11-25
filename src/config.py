"""Configuration settings for Local PDF Intelligence."""

from pathlib import Path
from typing import Optional

import pydantic_settings


class Settings(pydantic_settings.BaseSettings):
    """Application configuration with environment variable overrides."""

    # LM Studio connection
    lm_studio_base_url: str = "http://127.0.0.1:1234/v1"
    lm_studio_model_id: Optional[str] = None  # Auto-discovered from /models endpoint if None

    # Storage paths (relative to project root)
    data_dir: Path = Path("data/pdfs")
    db_path: Path = Path("db/local_pdf_intelligence.db")
    logs_dir: Path = Path("logs")

    # Upload limits (bytes)
    upload_max_file_size_bytes: int = 20 * 1024 * 1024  # 20 MiB

    # Processing limits
    index_worker_count: int = 1
    embedding_model_name: str = "text-embedding-nomic-embed-text-v1.5"
    embedding_device: str = "cpu"
    chunk_size_chars: int = 500
    chunk_overlap_chars: int = 100
    retrieval_top_k: int = 5
    context_budget_tokens: int = 2048

    # Server configuration
    bind_address: str = "127.0.0.1"
    bind_port: int = 8000
    log_level: str = "INFO"

    model_config = pydantic_settings.BaseSettingsConfig(
        env_file=".env",
        env_file_encoding="utf-8",
    )


def create_db_path() -> Path:
    """Return the absolute path to the database file."""
    return Settings().db_path.resolve()


def ensure_directories():
    """Create required directories if they do not exist."""
    settings = Settings()
    for directory in [settings.data_dir, settings.db_path.parent, settings.logs_dir]:
        directory.mkdir(parents=True, exist_ok=True)
