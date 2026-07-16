"""Regressionstest: ein langer Fehlertext in der PDF-Vorschau (z.B. 'Failed to
open file '<voller Pfad>'' bei einer korrupten Datei) darf nicht dazu fuehren,
dass das Hauptfenster in die Breite waechst, um den Text in einer Zeile
darzustellen. Vom Nutzer gemeldeter Bug: pdf_preview hatte weder Wortumbruch
noch eine Size Policy, die den Fensterausschlag verhindert - anders als
breadcrumb_label/status_label, die dasselbe Problem fuer lange Ordnerpfade
schon abfangen."""

from PySide6.QtWidgets import QSizePolicy


def test_pdf_preview_has_word_wrap_enabled(window):
    assert window.pdf_preview.wordWrap() is True


def test_pdf_preview_horizontal_size_policy_is_ignored(window):
    # QSizePolicy.Ignored: der Widget-Inhalt darf die Layout-/Fenstergroesse
    # nicht diktieren, egal wie lang der angezeigte Text ist.
    assert window.pdf_preview.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored


def test_long_error_text_does_not_grow_the_window(window, qapp):
    initial_size = window.size().toTuple()

    long_path_error = "Failed to open file '" + "/sehr/langer/pfad" * 20 + "/datei.pdf'."
    window.pdf_preview.setText(f"Vorschau nicht verfügbar:\ndatei.pdf\n\n{long_path_error}")
    qapp.processEvents()

    assert window.size().toTuple() == initial_size


def test_completely_unbreakable_token_does_not_grow_the_window(window, qapp):
    # Extremfall: ein "Wort" ganz ohne Trennzeichen (Leerzeichen, "/", "-"), an
    # dem selbst Wortumbruch nicht ansetzen kann - die Size Policy muss hier
    # allein reichen.
    initial_size = window.size().toTuple()

    window.pdf_preview.setText("X" * 300)
    qapp.processEvents()

    assert window.size().toTuple() == initial_size
