"""SQLite database layer with proper batching."""

import sqlite3
from pathlib import Path
from typing import List, Optional, Dict


class Database:
    """Thread-safe SQLite wrapper with proper connection management and batch operations."""

    def __init__(self, db_path: Path):
        self.db_path = db_path.resolve()
        self._ensure_tables()

    # ── Connection helpers ────────────────────────────────────────
    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # ── Schema ────────────────────────────────────────────────────
    def _ensure_tables(self):
        """Create all required tables if they do not exist."""
        with self._get_connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    sha256 TEXT UNIQUE,
                    size_bytes INTEGER NOT NULL,
                    page_count INTEGER DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Processing',
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    page_number INTEGER NOT NULL,
                    extracted_text TEXT,
                    extraction_status TEXT DEFAULT 'Success',
                    error_message TEXT,
                    UNIQUE(document_id, page_number),
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    page_id INTEGER NOT NULL,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    char_start INTEGER NOT NULL DEFAULT 0,
                    char_end INTEGER NOT NULL DEFAULT 0,
                    embedding_vector BLOB,
                    embedding_model TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
                    FOREIGN KEY(page_id) REFERENCES pages(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_page ON chunks(page_number);
                CREATE INDEX IF NOT EXISTS idx_docs_status ON documents(status);

                -- FTS5 virtual table for lexical retrieval (quoted column names)
                CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
                    [chunk_id] INTEGER PRIMARY KEY,
                    [text] TEXT,
                    content=chunks,
                    content='[chunk_id], [text]'
                );

                CREATE TRIGGER IF NOT EXISTS after_chunk_insert
                AFTER INSERT ON chunks
                BEGIN
                    INSERT INTO chunk_fts(chunk_id, text) VALUES(new.chunk_id, new.text);
                END;

                CREATE TRIGGER IF NOT EXISTS after_chunk_delete
                AFTER DELETE ON chunks
                BEGIN
                    INSERT INTO chunk_fts(chunk_id, text) VALUES(old.chunk_id, old.text)
                    WHEN old.chunk_id IS NOT NULL;
                END;

                CREATE TABLE IF NOT EXISTS chats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    status TEXT DEFAULT 'Sent' CHECK(status IN ('Sent', 'Received', 'Failed')),
                    FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id);

                CREATE TABLE IF NOT EXISTS message_citations (
                    chat_id INTEGER NOT NULL,
                    chunk_id INTEGER NOT NULL,
                    citation_order INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE,
                    FOREIGN KEY(chunk_id) REFERENCES chunks(id) ON DELETE CASCADE,
                    PRIMARY KEY(chat_id, chunk_id)
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    state TEXT NOT NULL DEFAULT 'Processing',
                    attempts INTEGER DEFAULT 0,
                    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    finished_at TIMESTAMP,
                    error_message TEXT,
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_document ON jobs(document_id);
                CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);
            """)

    # ── Document CRUD ─────────────────────────────────────────────
    def create_document(
        self, original_name: str, stored_path: str, sha256: str, size_bytes: int
    ) -> int:
        """Insert a new document record. Returns the document id."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO documents (original_name, stored_path, sha256, size_bytes, status) VALUES (?, ?, ?, ?, ?)",
                (original_name, stored_path, sha256, size_bytes, "Processing"),
            )
            conn.commit()
            return cursor.lastrowid

    def update_document_status(
        self, document_id: int, status: str, error_message: Optional[str] = None
    ):
        """Update document processing status."""
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE documents SET status=?, error_message=COALESCE(?, NULL), updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (status, error_message, document_id),
            )
            conn.commit()

    def get_documents(self) -> list[dict]:
        """Return all documents with their page counts."""
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM documents ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def get_document(self, document_id: int) -> Optional[dict]:
        """Return a single document record."""
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            return dict(row) if row else None

    def delete_document(self, document_id: int) -> bool:
        """Delete a document and all its derived records."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM documents WHERE id=?", (document_id,))
            conn.commit()
            return True

    def list_ready_documents(self) -> list[dict]:
        """Return only Ready documents."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE status='Ready' ORDER BY created_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Page CRUD ─────────────────────────────────────────────────
    def insert_page(self, document_id: int, page_number: int, text: Optional[str], status: str = "Success") -> int:
        """Insert or update a page record."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT OR REPLACE INTO pages (document_id, page_number, extracted_text, extraction_status) VALUES (?, ?, ?, ?)",
                (document_id, page_number, text, status),
            )
            conn.commit()
            return cursor.lastrowid

    def get_page(self, document_id: int, page_number: int) -> Optional[dict]:
        """Return a single page record."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM pages WHERE document_id=? AND page_number=?", (document_id, page_number)
            ).fetchone()
            return dict(row) if row else None

    # ── Chunk CRUD ────────────────────────────────────────────────
    def insert_chunk(self, chunk_data: dict):
        """Insert a single chunk record."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO chunks (document_id, page_id, page_number, chunk_index, text, char_start, char_end) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    chunk_data["document_id"],
                    chunk_data["page_id"],
                    chunk_data["page_number"],
                    chunk_data["chunk_index"],
                    chunk_data["text"],
                    chunk_data.get("char_start", 0),
                    chunk_data.get("char_end", len(chunk_data["text"])),
                ),
            )
            conn.commit()

    def insert_chunks_batch(self, chunks: list[dict]):
        """Insert a batch of chunk records with embeddings."""
        if not chunks:
            return
        with self._get_connection() as conn:
            for chunk in chunks:
                cursor = conn.execute(
                    "INSERT INTO chunks (document_id, page_id, page_number, chunk_index, text, char_start, char_end) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        chunk["document_id"],
                        chunk["page_id"],
                        chunk["page_number"],
                        chunk["chunk_index"],
                        chunk["text"],
                        chunk.get("char_start", 0),
                        chunk.get("char_end", len(chunk["text"])),
                    ),
                )
            conn.commit()

    def update_chunk_embedding(self, chunk_id: int, embedding_vector: bytes):
        """Update the embedding vector for a specific chunk."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "UPDATE chunks SET embedding_vector=?, embedding_model=? WHERE id=?",
                (embedding_vector, chunk_data["embedding_model"], chunk_id),
            )
            conn.commit()

    def get_chunks(self, document_id: Optional[int] = None) -> list[dict]:
        """Return all chunks, optionally filtered by document."""
        query = "SELECT * FROM chunks ORDER BY document_id, page_number, chunk_index"
        params = ()
        if document_id is not None:
            query += " WHERE document_id=?"
            params = (document_id,)

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    # ── FTS5 lexical retrieval ───────────────────────────────────
    def search_fts(self, query: str, limit: int = 10) -> list[dict]:
        """Lexical search using FTS5. Returns matching chunks with rank."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT chunk_id, score FROM chunk_fts WHERE chunk_fts MATCH ? ORDER BY score DESC LIMIT ?",
                (query, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_chunk_from_fts(self, chunk_id: int) -> Optional[dict]:
        """Get full chunk record from FTS5 result."""
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM chunks WHERE id=?", (chunk_id,)).fetchone()
            return dict(row) if row else None

    # ── Chat history ──────────────────────────────────────────────
    def create_chat(self, title: Optional[str] = None) -> int:
        """Create a new chat session."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO chats (title, created_at, updated_at) VALUES (?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                (title,),
            )
            conn.commit()
            return cursor.lastrowid

    def get_chat(self, chat_id: int) -> Optional[dict]:
        """Return a single chat session."""
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            return dict(row) if row else None

    def get_chat_messages(self, chat_id: int) -> list[dict]:
        """Return all messages in a chat session."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE chat_id=? ORDER BY created_at ASC", (chat_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def insert_message(self, chat_id: int, role: str, content: str, status: str = "Sent") -> int:
        """Insert a chat message."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO messages (chat_id, role, content, created_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
                (chat_id, role, content),
            )
            conn.commit()
            return cursor.lastrowid

    def insert_citation(self, chat_id: int, chunk_id: int, citation_order: int):
        """Link a message to its supporting chunks."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO message_citations (chat_id, chunk_id, citation_order) VALUES (?, ?, ?)",
                (chat_id, chunk_id, citation_order),
            )
            conn.commit()

    def delete_chat(self, chat_id: int):
        """Delete a chat session and all its messages."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM message_citations WHERE chat_id=?", (chat_id,))
            conn.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
            conn.execute("DELETE FROM chats WHERE id=?", (chat_id,))
            conn.commit()

    # ── Job tracking ──────────────────────────────────────────────
    def create_job(self, document_id: int) -> int:
        """Create a job record for background processing."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO jobs (document_id, state, attempts, started_at) VALUES (?, 'Processing', 0, CURRENT_TIMESTAMP)",
                (document_id,),
            )
            conn.commit()
            return cursor.lastrowid

    def update_job(self, job_id: int, state: str, error_message: Optional[str] = None):
        """Update a job's status."""
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE jobs SET state=?, error_message=COALESCE(?, NULL), finished_at=CURRENT_TIMESTAMP WHERE id=?",
                (state, error_message, job_id),
            )
            conn.commit()

    def get_jobs(self) -> list[dict]:
        """Return all active/recent jobs."""
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY started_at DESC").fetchall()
            return [dict(r) for r in rows]

    def get_job(self, job_id: int) -> Optional[dict]:
        """Return a single job record."""
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    def get_jobs_by_document(self, document_id: int) -> list[dict]:
        """Return all jobs for a specific document."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE document_id=? ORDER BY started_at DESC", (document_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def cancel_job(self, job_id: int):
        """Cancel a processing job."""
        with self._get_connection() as conn:
            conn.execute("UPDATE jobs SET state='Cancelled', error_message='Cancelled by user' WHERE id=?", (job_id,))
            conn.commit()


# ── Table creation helper (for testing) ────────────────────────

def create_test_db(db_path: Path):
    """Create a fresh test database with tables but no data."""
    db = Database(db_path)
    # Drop existing tables and recreate them
    with db._get_connection() as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        for table in ["chunk_fts", "chunks", "pages", "messages", "message_citations", "chats", "documents"]:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute("PRAGMA foreign_keys = ON")
        db._ensure_tables()
