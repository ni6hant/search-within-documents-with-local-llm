"""Bounded in-process background worker queue for document indexing."""

import logging
import queue
import threading
from typing import Any

from .database import Database
from .document_processor import DocumentProcessor

logger = logging.getLogger(__name__)


class IndexingWorker:
    """Process queued document IDs with a fixed number of worker threads."""

    def __init__(self, db: Database, processor: DocumentProcessor, worker_count: int = 1):
        self.db = db
        self.processor = processor
        self.queue: queue.Queue[int] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._worker_count = max(1, int(worker_count))

    def start(self) -> None:
        recovered = self.db.recover_stale_jobs()
        if recovered:
            logger.info("Recovered %s interrupted jobs as failed", recovered)
        if self._threads:
            return
        for index in range(self._worker_count):
            thread = threading.Thread(
                target=self._run, name=f"index-worker-{index}", daemon=True
            )
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        for _ in self._threads:
            self.queue.put(-1)
        for thread in self._threads:
            thread.join(timeout=5)
        self._threads.clear()

    def submit(self, document_id: int) -> None:
        self.queue.put(document_id)

    def pending(self) -> int:
        return self.queue.qsize()

    def _run(self) -> None:
        while True:
            document_id = self.queue.get()
            try:
                if document_id == -1:
                    return
                doc = self.db.get_document(document_id)
                if not doc or doc["status"] != "Processing":
                    logger.info("Skipping document %s: no longer active", document_id)
                    continue
                self.processor.index_document(document_id)
            except Exception as exc:
                logger.exception("Worker failed on document %s: %s", document_id, type(exc).__name__)
                if document_id > 0:
                    self.db.update_document_status(
                        document_id, "Failed", f"Worker error: {type(exc).__name__}"
                    )
                    self._fail_latest_job(document_id)
            finally:
                self.queue.task_done()

    def _fail_latest_job(self, document_id: int) -> None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id FROM jobs WHERE document_id=? ORDER BY id DESC LIMIT 1",
                (document_id,),
            ).fetchone()
        if row:
            self.db.update_job(int(row["id"]), "Failed", "Worker error")
