import fitz
import pytest

from core.pdf_reader import PdfReader

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _make_pdf(path, text="Testinhalt", width=None, height=None):
    doc = fitz.open()
    page = doc.new_page(width=width, height=height) if width else doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def test_extract_text_returns_inserted_text(tmp_path):
    p = tmp_path / "normal.pdf"
    _make_pdf(p, "Rechnung Musterfirma GmbH")

    text = PdfReader.extract_text(p)

    assert "Rechnung Musterfirma GmbH" in text


def test_extract_text_concatenates_all_pages(tmp_path):
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Seite eins")
    doc.new_page().insert_text((72, 72), "Seite zwei")
    p = tmp_path / "multi.pdf"
    doc.save(p)
    doc.close()

    text = PdfReader.extract_text(p)

    assert "Seite eins" in text
    assert "Seite zwei" in text


def test_render_first_page_returns_png_bytes(tmp_path):
    p = tmp_path / "normal.pdf"
    _make_pdf(p)

    img = PdfReader.render_first_page(p)

    assert img[:8] == PNG_MAGIC


def test_extract_text_raises_on_corrupt_file(tmp_path):
    p = tmp_path / "corrupt.pdf"
    p.write_bytes(b"NOT A REAL PDF FILE JUST TEXT" * 20)

    with pytest.raises(Exception):
        PdfReader.extract_text(p)


def test_render_first_page_raises_on_corrupt_file(tmp_path):
    p = tmp_path / "corrupt.pdf"
    p.write_bytes(b"NOT A REAL PDF FILE JUST TEXT" * 20)

    with pytest.raises(Exception):
        PdfReader.render_first_page(p)


def test_extract_text_raises_on_empty_file(tmp_path):
    p = tmp_path / "empty.pdf"
    p.write_bytes(b"")

    with pytest.raises(Exception):
        PdfReader.extract_text(p)


def test_render_first_page_raises_on_password_protected_pdf(tmp_path):
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Secret content")
    p = tmp_path / "protected.pdf"
    doc.save(p, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret123", owner_pw="owner123")
    doc.close()

    with pytest.raises(Exception):
        PdfReader.render_first_page(p)


def test_extract_text_raises_on_password_protected_pdf(tmp_path):
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Secret content")
    p = tmp_path / "protected.pdf"
    doc.save(p, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret123", owner_pw="owner123")
    doc.close()

    with pytest.raises(Exception):
        PdfReader.extract_text(p)


@pytest.mark.slow
def test_render_first_page_on_maximum_size_page_is_very_expensive(tmp_path):
    """Dokumentiert den DoS-Befund aus TODO.md: render_first_page() rendert immer mit
    festem 3x-Zoom, unabhaengig von der Seitengroesse. Eine Seite an der vom
    PDF-Standard erlaubten Obergrenze (14400x14400pt) ergibt einen ~5,3-GB-Rohpuffer
    und dauert mehrere Sekunden - deshalb als 'slow' markiert und nicht Teil des
    Standard-Testlaufs (siehe README: `pytest -m "not slow"`)."""
    p = tmp_path / "huge.pdf"
    _make_pdf(p, "Huge page", width=14400, height=14400)

    img = PdfReader.render_first_page(p)

    assert img[:8] == PNG_MAGIC
