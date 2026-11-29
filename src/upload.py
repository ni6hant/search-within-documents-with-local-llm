"""Minimal streaming multipart/form-data parser for PDF uploads."""

import logging
import os
import tempfile
from pathlib import Path
from typing import Iterator

from starlette.requests import Request

logger = logging.getLogger(__name__)


def _boundary(content_type: str) -> bytes | None:
    for part in content_type.split(";"):
        part = part.strip()
        if part.lower().startswith("boundary="):
            value = part.split("=", 1)[1].strip().strip('"')
            return value.encode("ascii", errors="ignore")
    return None


class _Reader:
    def __init__(self, stream):
        self.stream = stream
        self.buffer = bytearray()
        self.finished = False

    def _fill(self) -> bool:
        if self.finished:
            return False
        chunk = self.stream.read(64 * 1024)
        if not chunk:
            self.finished = True
            return False
        self.buffer.extend(chunk)
        return True

    def readline(self, limit: int = 8192) -> bytes:
        while True:
            index = self.buffer.find(b"\r\n")
            if index >= 0:
                line = bytes(self.buffer[:index + 2])
                del self.buffer[:index + 2]
                return line
            if len(self.buffer) > limit:
                raise ValueError("Multipart header line too long")
            if not self._fill():
                line = bytes(self.buffer)
                self.buffer.clear()
                return line

    def stream_until(self, marker: bytes, sink) -> bool:
        while True:
            index = self.buffer.find(marker)
            if index >= 0:
                sink.write(self.buffer[:index])
                del self.buffer[:index + len(marker)]
                return True
            keep = len(marker) - 1
            if len(self.buffer) > keep:
                sink.write(self.buffer[:-keep])
                del self.buffer[:-keep]
            if not self._fill():
                sink.write(self.buffer)
                self.buffer.clear()
                return False


async def stream_uploads(request: Request, max_files: int = 50) -> list[tuple[str, Path]]:
    """Stream multipart parts to temporary files on disk."""
    boundary = _boundary(request.headers.get("content-type", ""))
    if not boundary:
        raise ValueError("Missing multipart boundary")

    spool = tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    created: list[Path] = []
    try:
        async for chunk in request.stream():
            spool.write(chunk)
        spool.seek(0)
        reader = _Reader(spool)
        marker = b"--" + boundary
        results: list[tuple[str, Path]] = []

        first = reader.readline()
        if first.strip() != marker:
            raise ValueError("Invalid multipart start")

        while len(results) < max_files:
            headers: dict[str, str] = {}
            while True:
                line = reader.readline()
                if line in (b"\r\n", b"", b"\n"):
                    break
                name, _, value = line.decode("utf-8", errors="ignore").partition(":")
                headers[name.strip().lower()] = value.strip()

            disposition = headers.get("content-disposition", "")
            filename = ""
            for token in disposition.split(";"):
                token = token.strip()
                if token.lower().startswith("filename="):
                    filename = token.split("=", 1)[1].strip().strip('"')
            is_file = "filename=" in disposition.lower()

            suffix = Path(filename).suffix if filename else ".bin"
            if suffix.lower() not in (".pdf", ".docx", ".xlsx"):
                suffix = ".bin"
            handle = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            path = Path(handle.name)
            created.append(path)
            try:
                found = reader.stream_until(b"\r\n" + marker, handle)
                handle.close()
            except Exception:
                handle.close()
                path.unlink(missing_ok=True)
                raise

            if is_file:
                results.append((filename or "upload.pdf", path))
            else:
                path.unlink(missing_ok=True)

            if not found:
                break
            following = reader.readline()
            if following.strip() == marker + b"--":
                break

        return results
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    finally:
        spool.close()
