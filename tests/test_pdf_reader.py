import time

import fitz
import pytest

from core.pdf_reader import MAX_PREVIEW_DIMENSION, PdfReader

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


def test_render_first_page_caps_resolution_for_oversized_pages(tmp_path):
    """Regressionstest fuer den DoS-Fix aus TODO.md: render_first_page() deckelt den
    Zoomfaktor jetzt an der Seitengroesse, statt immer mit festem 3x-Zoom zu rendern.
    Eine Seite an der vom PDF-Standard erlaubten Obergrenze (14400x14400pt) waere bei
    festem 3x-Zoom ein ~5,3-GB-Rohpuffer und mehrere Sekunden Rechenzeit gewesen -
    jetzt bleibt die laengere Bildkante unter MAX_PREVIEW_DIMENSION Pixeln und die
    Berechnung ist schnell."""
    p = tmp_path / "huge.pdf"
    _make_pdf(p, "Huge page", width=14400, height=14400)

    start = time.time()
    img = PdfReader.render_first_page(p)
    elapsed = time.time() - start

    assert img[:8] == PNG_MAGIC
    assert elapsed < 5, f"Rendering dauerte {elapsed:.1f}s - Deckelung wirkt nicht mehr"

    rendered = fitz.Pixmap(img)
    assert max(rendered.width, rendered.height) <= MAX_PREVIEW_DIMENSION


def test_render_first_page_keeps_3x_zoom_for_normal_sized_pages(tmp_path):
    """Normale Seitengroessen duerfen durch die Deckelung nicht beeintraechtigt
    werden - sie liegen weit unter MAX_PREVIEW_DIMENSION und sollen weiterhin beim
    bisherigen 3x-Zoom bleiben."""
    p = tmp_path / "normal.pdf"

    doc = fitz.open()
    page = doc.new_page()  # Standardgroesse von fitz: A4 (595x842pt)
    page.insert_text((72, 72), "Normal page")
    expected_width = round(page.rect.width * 3)
    expected_height = round(page.rect.height * 3)
    doc.save(p)
    doc.close()

    img = PdfReader.render_first_page(p)
    rendered = fitz.Pixmap(img)

    assert rendered.width == expected_width
    assert rendered.height == expected_height
