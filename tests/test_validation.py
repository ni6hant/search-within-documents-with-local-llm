"""Validation and error-handling tests."""

from pathlib import Path

from src.database import Database
from src.pdf_extractor import PDFExtractor


def test_pdf_signature_valid(tmp_path):
    path = tmp_path / "ok.pdf"
    path.write_bytes(b"%PDF-1.7\n")
    assert PDFExtractor().is_pdf_valid(path) is True


def test_pdf_signature_invalid(tmp_path):
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"This is not a PDF")
    assert PDFExtractor().is_pdf_valid(path) is False


def test_empty_file_rejected(tmp_path, processor):
    path = tmp_path / "empty.pdf"
    path.write_bytes(b"")
    status = processor.validate(path, "empty.pdf")
    assert status[0] is False
    assert "empty" in status[1].lower()


def test_size_limit_enforced(tmp_path, processor, settings):
    import shutil

    source = Path("data/pdfs/scammer-agent.pdf")
    target = tmp_path / "big.pdf"
    shutil.copyfile(source, target)
    settings.upload_max_file_size_bytes = 1024
    processor.settings = settings
    ok, message = processor.validate(target, "big.pdf")
    assert ok is False
    assert "limit" in message.lower()


def test_non_pdf_extension_rejected(tmp_path, processor):
    path = tmp_path / "notes.txt"
    path.write_bytes(b"just text")
    ok, message = processor.validate(path, "notes.txt")
    assert ok is False
    assert "PDF" in message


def test_corrupt_pdf_rejected(tmp_path, processor):
    path = tmp_path / "corrupt.pdf"
    path.write_bytes(b"%PDF-1.4\n%broken object\n")
    ok, message = processor.validate(path, "corrupt.pdf")
    assert ok is False


def test_encrypted_pdf_reported(tmp_path):
    import pymupdf

    path = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret")
    doc.save(str(path), encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    doc.close()
    result = PDFExtractor().extract_document(path)
    assert result["is_encrypted"] is True


def test_no_text_pdf_detected(make_pdf):
    from src.pdf_extractor import PDFExtractor

    path = make_pdf("scan.pdf", ["", ""])
    result = PDFExtractor().extract_document(Path(path))
    assert result["is_scanned_only"] is True
    assert all(p["extracted_text"] is None for p in result["pages"])


def test_database_uses_foreign_keys(settings, tmp_path):
    db = Database(tmp_path / "fk.db")
    with db.connection() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
