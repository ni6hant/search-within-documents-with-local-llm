"""SQLite persistence layer for Local PDF Intelligence."""

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np


class Database:
    """Thread-safe SQLite store with WAL mode and transactional writes."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self._ensure_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    @contextmanager
    def connection(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _blob(value: Any) -> bytes | None:
        if value is None:
            return None
        if isinstance(value, bytes):
            return value
        return np.asarray(value, dtype=np.float32).tobytes()

    def _ensure_schema(self) -> None:
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    sha256 TEXT UNIQUE,
                    size_bytes INTEGER NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Processing',
                    error_message TEXT,
                    extractor_version TEXT NOT NULL DEFAULT 'pymupdf-1',
                    embedding_model TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    page_number INTEGER NOT NULL,
                    extracted_text TEXT,
                    extraction_status TEXT NOT NULL DEFAULT 'Success',
                    error_message TEXT,
                    char_count INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(document_id, page_number)
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    original_name TEXT NOT NULL,
                    text TEXT NOT NULL,
                    char_start INTEGER NOT NULL DEFAULT 0,
                    char_end INTEGER NOT NULL DEFAULT 0,
                    embedding BLOB,
                    embedding_model TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_page ON chunks(page_number);

                CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
                    chunk_id UNINDEXED,
                    text,
                    tokenize = 'unicode61 remove_diacritics 2'
                );

                CREATE TABLE IF NOT EXISTS chats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Sent',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);

                CREATE TABLE IF NOT EXISTS message_citations (
                    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                    chunk_id INTEGER NOT NULL,
                    source_id TEXT NOT NULL,
                    citation_order INTEGER NOT NULL,
                    PRIMARY KEY (message_id, source_id)
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    state TEXT NOT NULL DEFAULT 'Queued',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    finished_at TEXT,
                    error_message TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);
                """
            )

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    # Documents
    def create_document(
        self,
        original_name: str,
        stored_path: str,
        sha256: str,
        size_bytes: int,
    ) -> int:
        with self._write_lock, self.connection() as conn:
            cur = conn.execute(
                "INSERT INTO documents (original_name, stored_path, sha256, size_bytes, status) "
                "VALUES (?, ?, ?, ?, 'Processing')",
                (original_name, stored_path, sha256, size_bytes),
            )
            return int(cur.lastrowid)

    def find_document_by_hash(self, sha256: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(
                conn.execute("SELECT * FROM documents WHERE sha256=?", (sha256,)).fetchone()
            )

    def update_document_status(
        self, document_id: int, status: str, error_message: str | None = None,
        page_count: int | None = None,
    ) -> None:
        with self._write_lock, self.connection() as conn:
            conn.execute(
                "UPDATE documents SET status=?, error_message=?, "
                "page_count=COALESCE(?, page_count), updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (status, error_message, page_count, document_id),
            )

    def set_embedding_model(self, document_id: int, model: str) -> None:
        with self._write_lock, self.connection() as conn:
            conn.execute(
                "UPDATE documents SET embedding_model=? WHERE id=?", (model, document_id)
            )

    def get_document(self, document_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(
                conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            )

    def list_documents(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM documents ORDER BY id DESC"
            ).fetchall()]

    def list_ready_documents(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM documents WHERE status='Ready' ORDER BY id DESC"
            ).fetchall()]

    def mark_document_unavailable(self, document_id: int) -> None:
        with self._write_lock, self.connection() as conn:
            conn.execute(
                "UPDATE documents SET status='Deleting' WHERE id=?", (document_id,)
            )

    def delete_document(self, document_id: int) -> bool:
        with self._write_lock, self.connection() as conn:
            chunk_ids = [
                int(r[0]) for r in conn.execute(
                    "SELECT id FROM chunks WHERE document_id=?", (document_id,)
                ).fetchall()
            ]
            for chunk_id in chunk_ids:
                conn.execute("DELETE FROM chunk_fts WHERE chunk_id=?", (str(chunk_id),))
            conn.execute("DELETE FROM message_citations WHERE chunk_id IN (%s)" % (
                ",".join("?" for _ in chunk_ids) if chunk_ids else "NULL"
            ), chunk_ids)
            conn.execute("DELETE FROM chunks WHERE document_id=?", (document_id,))
            conn.execute("DELETE FROM pages WHERE document_id=?", (document_id,))
            conn.execute("DELETE FROM jobs WHERE document_id=?", (document_id,))
            conn.execute("DELETE FROM documents WHERE id=?", (document_id,))
            return True

    # Pages
    def insert_page(
        self, document_id: int, page_number: int, text: str | None,
        status: str = "Success", error_message: str | None = None,
    ) -> int:
        with self._write_lock, self.connection() as conn:
            cur = conn.execute(
                "INSERT INTO pages (document_id, page_number, extracted_text, "
                "extraction_status, error_message, char_count) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(document_id, page_number) DO UPDATE SET "
                "extracted_text=excluded.extracted_text, "
                "extraction_status=excluded.extraction_status, "
                "error_message=excluded.error_message, char_count=excluded.char_count",
                (document_id, page_number, text, status, error_message, len(text or "")),
            )
            return int(cur.lastrowid)

    def get_page(self, document_id: int, page_number: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute(
                "SELECT * FROM pages WHERE document_id=? AND page_number=?",
                (document_id, page_number),
            ).fetchone())

    def list_pages(self, document_id: int) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM pages WHERE document_id=? ORDER BY page_number",
                (document_id,),
            ).fetchall()]

    # Chunks and vectors
    def insert_chunks(self, chunks: list[dict[str, Any]]) -> list[int]:
        ids: list[int] = []
        with self._write_lock, self.connection() as conn:
            for chunk in chunks:
                cur = conn.execute(
                    "INSERT INTO chunks (document_id, page_id, page_number, chunk_index, "
                    "original_name, text, char_start, char_end, embedding, embedding_model) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        chunk["document_id"], chunk["page_id"], chunk["page_number"],
                        chunk["chunk_index"], chunk["original_name"], chunk["text"],
                        chunk.get("char_start", 0), chunk.get("char_end", len(chunk["text"])),
                        self._blob(chunk.get("embedding")), chunk.get("embedding_model"),
                    ),
                )
                chunk_id = int(cur.lastrowid)
                ids.append(chunk_id)
                conn.execute(
                    "INSERT INTO chunk_fts (chunk_id, text) VALUES (?, ?)",
                    (str(chunk_id), chunk["text"]),
                )
            conn.commit()
        return ids

    def update_chunk_embedding(self, chunk_id: int, embedding: bytes, model: str) -> None:
        with self._write_lock, self.connection() as conn:
            conn.execute(
                "UPDATE chunks SET embedding=?, embedding_model=? WHERE id=?",
                (self._blob(embedding), model, chunk_id),
            )

    def list_chunks(self, document_ids: list[int] | None = None) -> list[dict[str, Any]]:
        sql = "SELECT c.* FROM chunks c"
        params: list[Any] = []
        if document_ids is not None:
            if not document_ids:
                return []
            placeholders = ",".join("?" for _ in document_ids)
            sql += f" WHERE c.document_id IN ({placeholders})"
            params = list(document_ids)
        sql += " ORDER BY c.id"
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def search_fts(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        safe = self._fts_query(query)
        if not safe:
            return []
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT chunk_id, bm25(chunk_fts) AS score FROM chunk_fts "
                "WHERE chunk_fts MATCH ? ORDER BY score LIMIT ?",
                (safe, limit),
            ).fetchall()
            return [{"chunk_id": int(r["chunk_id"]), "score": float(r["score"])} for r in rows]

    @staticmethod
    def _fts_query(query: str) -> str:
        import re
        terms = re.findall(r"[\w]+", query, flags=re.UNICODE)
        if not terms:
            return ""
        return " OR ".join(f'"{t}"' for t in terms[:12])

    def get_chunk(self, chunk_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute("SELECT * FROM chunks WHERE id=?", (chunk_id,)).fetchone())

    # Chats, messages, citations
    def create_chat(self, title: str = "New chat") -> int:
        with self._write_lock, self.connection() as conn:
            cur = conn.execute("INSERT INTO chats (title) VALUES (?)", (title,))
            return int(cur.lastrowid)

    def list_chats(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM chats ORDER BY updated_at DESC, id DESC"
            ).fetchall()]

    def get_chat(self, chat_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone())

    def delete_chat(self, chat_id: int) -> None:
        with self._write_lock, self.connection() as conn:
            conn.execute("DELETE FROM chats WHERE id=?", (chat_id,))

    def list_messages(self, chat_id: int) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM messages WHERE chat_id=? ORDER BY id", (chat_id,)
            ).fetchall()]

    def insert_message(
        self, chat_id: int, role: str, content: str, status: str = "Sent",
        citations: list[dict[str, Any]] | None = None,
    ) -> int:
        with self._write_lock, self.connection() as conn:
            cur = conn.execute(
                "INSERT INTO messages (chat_id, role, content, status) VALUES (?, ?, ?, ?)",
                (chat_id, role, content, status),
            )
            message_id = int(cur.lastrowid)
            for order, citation in enumerate(citations or []):
                conn.execute(
                    "INSERT OR IGNORE INTO message_citations "
                    "(message_id, chunk_id, source_id, citation_order) VALUES (?, ?, ?, ?)",
                    (message_id, int(citation["chunk_id"]), citation["source_id"], order),
                )
            conn.execute("UPDATE chats SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (chat_id,))
            return message_id

    def get_citations(self, message_id: int) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT mc.message_id, mc.chunk_id, mc.source_id, mc.citation_order, "
                "c.original_name AS filename, c.page_number, c.text AS excerpt "
                "FROM message_citations mc "
                "LEFT JOIN chunks c ON c.id = mc.chunk_id "
                "WHERE mc.message_id=? ORDER BY mc.citation_order",
                (message_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # Jobs
    def create_job(self, document_id: int) -> int:
        with self._write_lock, self.connection() as conn:
            cur = conn.execute(
                "INSERT INTO jobs (document_id, state) VALUES (?, 'Queued')", (document_id,)
            )
            return int(cur.lastrowid)

    def update_job(
        self, job_id: int, state: str, error_message: str | None = None
    ) -> None:
        with self._write_lock, self.connection() as conn:
            conn.execute(
                "UPDATE jobs SET state=?, error_message=?, "
                "finished_at=CASE WHEN ? IN ('Ready','Failed','Cancelled') "
                "THEN CURRENT_TIMESTAMP ELSE finished_at END WHERE id=?",
                (state, error_message, state, job_id),
            )

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            return self._row(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def list_jobs(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM jobs ORDER BY id DESC LIMIT 100"
            ).fetchall()]

    def recover_stale_jobs(self) -> int:
        with self._write_lock, self.connection() as conn:
            rows = conn.execute(
                "SELECT j.id, j.document_id FROM jobs j "
                "JOIN documents d ON d.id=j.document_id "
                "WHERE j.state IN ('Queued','Processing') AND d.status IN ('Processing','Queued')"
            ).fetchall()
            for row in rows:
                conn.execute(
                    "UPDATE jobs SET state='Failed', "
                    "error_message='Interrupted by restart' WHERE id=?", (row["id"],)
                )
                conn.execute(
                    "UPDATE documents SET status='Failed', "
                    "error_message='Interrupted by restart' WHERE id=?", (row["document_id"],)
                )
            return len(rows)
