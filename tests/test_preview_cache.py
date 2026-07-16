"""Regressionstests fuer das Vorschau-Caching aus TODO.md: wiederholtes
Anzeigen derselben PDF (z.B. beim Hin- und Herblaettern) soll nicht jedes Mal
erneut ueber PyMuPDF rendern."""

import fitz


def _make_pdf(path, text="Testinhalt"):
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def test_repeated_show_of_same_pdf_renders_only_once(window, tmp_path, monkeypatch):
    p = tmp_path / "a.pdf"
    _make_pdf(p)

    window.pdfs = [p]
    window.current_index = 0

    call_count = {"n": 0}
    from core.pdf_reader import PdfReader

    original_render = PdfReader.render_first_page

    def counting_render(pdf_path):
        call_count["n"] += 1
        return original_render(pdf_path)

    monkeypatch.setattr(PdfReader, "render_first_page", staticmethod(counting_render))

    window.show_current_pdf()
    window.show_current_pdf()
    window.show_current_pdf()

    assert call_count["n"] == 1


def test_cache_invalidates_when_file_changes(window, tmp_path, monkeypatch):
    p = tmp_path / "a.pdf"
    _make_pdf(p, "Version 1")

    window.pdfs = [p]
    window.current_index = 0

    call_count = {"n": 0}
    from core.pdf_reader import PdfReader

    original_render = PdfReader.render_first_page

    def counting_render(pdf_path):
        call_count["n"] += 1
        return original_render(pdf_path)

    monkeypatch.setattr(PdfReader, "render_first_page", staticmethod(counting_render))

    window.show_current_pdf()
    assert call_count["n"] == 1

    # Datei mit neuem Inhalt UND garantiert veraenderter mtime ueberschreiben.
    import os
    import time

    time.sleep(0.01)
    _make_pdf(p, "Version 2 - komplett anderer Inhalt")
    os.utime(p, None)

    window.show_current_pdf()

    assert call_count["n"] == 2


def test_cache_is_bounded_to_max_entries(window, tmp_path):
    window.pdfs = []
    for i in range(window.PREVIEW_CACHE_MAX_ENTRIES + 5):
        p = tmp_path / f"scan{i}.pdf"
        _make_pdf(p, f"Dokument {i}")
        window.pdfs.append(p)

    for i in range(len(window.pdfs)):
        window.current_index = i
        window.show_current_pdf()

    assert len(window._preview_cache) <= window.PREVIEW_CACHE_MAX_ENTRIES
