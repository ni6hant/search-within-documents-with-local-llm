"""Test utilities for database."""

import pytest
from pathlib import Path


@pytest.fixture(scope="session")
def temp_db_path():
    """Return a temporary SQLite database path for tests."""
    return Path("tests/test_database.db")


@pytest.fixture(autouse=True)
def clean_test_db(temp_db_path):
    """Ensure test database is clean before each test."""
    if temp_db_path.exists():
        temp_db_path.unlink()


@pytest.fixture
def db(temp_db_path):
    """Create and yield a fresh Database instance, cleaned after each test."""
    from src.database import Database
    
    # Remove any existing tables
    with open(temp_db_path, "wb") as f:
        f.write(b"")  # Empty file to start fresh
    
    db = Database(temp_db_path)
    yield db
    
    # Cleanup
    if temp_db_path.exists():
        temp_db_path.unlink()


@pytest.fixture
def mock_embedder():
    """Mock embedding service for tests that need embeddings."""
    from unittest.mock import Mock
    
    embedder = Mock()
    test_chunk_text = "This is a test chunk of text for embedding purposes."
    expected_embedding = (0.1, 0.2, 0.3, 0.4, 0.5) * 768  # 768-dim vector
    
    embedder.encode.return_value = [expected_embedding]
    return embedder
