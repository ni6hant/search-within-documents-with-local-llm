"""Shared test configuration."""
import pytest
from pathlib import Path


# Create a unique test database path for each test session
test_db_path = Path("tests/test_database.db")


@pytest.fixture(scope="session")
def db_session():
    """Create and yield the database path. Clean up once per session."""
    if test_db_path.exists():
        try:
            test_db_path.unlink()
        except PermissionError:
            pass  # Another process may have it open
    return test_db_path


@pytest.fixture
def db(db_session):
    """Create a fresh database for each test."""
    from src.database import Database
    
    if test_db_path.exists():
        try:
            test_db_path.unlink()
        except PermissionError:
            pass  # Another process may have it open
    
    db = Database(test_db_path)
    
    # Ensure tables exist
    db._ensure_tables()
    
    yield db
    
    # Cleanup after test
    if test_db_path.exists():
        try:
            test_db_path.unlink()
        except PermissionError:
            pass
