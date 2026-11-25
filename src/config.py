"""Typed application configuration for Local PDF Intelligence."""

from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration, overridable via environment variables or .env."""

    lm_studio_base_url: str = "http://127.0.0.1:1234/v1"
    lm_studio_model_id: str = "nvidia/nemotron-3-nano-4b"
    lm_studio_timeout_seconds: float = 120.0
    lm_studio_max_tokens: int = 768
    lm_studio_temperature: float = 0.2

    data_dir: Path = Path("data/pdfs")
    db_path: Path = Path("db/local_pdf_intelligence.db")
    logs_dir: Path = Path("logs")

    upload_max_file_size_bytes: int = 20 * 1024 * 1024
    index_worker_count: int = 1

    embedding_model_name: str = "hashed-lexical-v1"
    embedding_device: str = "cpu"
    embedding_dimensions: int = 384
    embedding_batch_size: int = 32

    chunk_size_chars: int = 900
    chunk_overlap_chars: int = 150

    retrieval_top_k: int = 6
    context_budget_chars: int = 9000
    retrieval_min_score: float = 0.0

    bind_address: str = "127.0.0.1"
    bind_port: int = 8000
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def ensure_directories(self) -> None:
        for directory in (self.data_dir, self.db_path.parent, self.logs_dir):
            directory.mkdir(parents=True, exist_ok=True)


settings = Settings()
