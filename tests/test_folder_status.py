"""Regressionstests fuer den 'stiller Fehlschlag bei nicht existierendem Ordner'-
Bug aus TODO.md (Bug 9). update_info_panel() muss drei Zustaende unterscheiden:
kein Ordner gewaehlt, Ordner gewaehlt aber nicht (mehr) vorhanden, und Ordner
vorhanden aber leer."""


def test_status_message_when_no_folder_chosen_yet(window):
    window.folder = None
    window.pdfs = []

    window.update_info_panel()

    assert window.status_label.text() == "Keine PDF ausgewählt"


def test_status_message_for_missing_folder(window, tmp_path):
    missing = tmp_path / "does_not_exist"
    window.folder = str(missing)
    window.pdfs = []

    window.update_info_panel()

    assert "nicht gefunden" in window.status_label.text()
    assert str(missing) in window.status_label.text()


def test_status_message_for_existing_empty_folder(window, tmp_path):
    window.folder = str(tmp_path)
    window.pdfs = []

    window.update_info_panel()

    assert window.status_label.text() == "Keine PDFs in diesem Ordner gefunden."


def test_status_message_for_folder_with_pdfs(window, tmp_path):
    from pathlib import Path

    window.folder = str(tmp_path)
    window.pdfs = [Path(tmp_path) / "scan0001.pdf"]
    window.current_index = 0
    window.results = {}

    window.update_info_panel()

    assert window.status_label.text() == "PDF 1 von 1 — scan0001.pdf"


def test_load_folder_with_missing_path_does_not_crash(window, tmp_path, monkeypatch):
    monkeypatch.setattr(window, "start_ai_batch", lambda: None)

    missing = tmp_path / "does_not_exist"
    window.load_folder(str(missing))

    assert window.pdfs == []
    assert "nicht gefunden" in window.status_label.text()
