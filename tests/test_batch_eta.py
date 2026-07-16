"""Regressionstests fuer die Restzeit-Schaetzung aus TODO.md: on_ai_finished()
zeigt jetzt eine ETA an, solange noch Dateien im aktuellen Batch offen sind."""

import time


def test_eta_label_shows_estimate_while_batch_running(window):
    window._batch_generation = 1
    window._ai_batch_total = 4
    window._ai_batch_done = 0
    window._batch_start_time = time.monotonic() - 2  # 2s "vergangen"
    window.results = {}
    window.pdfs = []

    from pathlib import Path

    window.on_ai_finished(Path("/tmp/a.pdf"), {"sender": "A"}, 1)

    text = window.ai_eta_label.text()
    assert "1 von 4" in text
    assert "verbleibend" in text


def test_eta_label_cleared_when_batch_completes(window):
    window._batch_generation = 1
    window._ai_batch_total = 1
    window._ai_batch_done = 0
    window._batch_start_time = time.monotonic()
    window.results = {}
    window.pdfs = []

    from pathlib import Path

    window.on_ai_finished(Path("/tmp/a.pdf"), {"sender": "A"}, 1)

    assert window.ai_eta_label.text() == ""
    assert window.ai_status_label.text() == "Analyse abgeschlossen"


def test_on_ai_finished_does_not_crash_without_batch_start_time(window):
    # start_ai_batch() setzt _batch_start_time normalerweise; falls
    # on_ai_finished() dennoch ohne vorherigen Batch-Start aufgerufen wird
    # (z.B. in Tests), darf das nicht mit einem TypeError crashen.
    window._batch_generation = 1
    window._ai_batch_total = 3
    window._ai_batch_done = 0
    window._batch_start_time = None
    window.results = {}
    window.pdfs = []

    from pathlib import Path

    window.on_ai_finished(Path("/tmp/a.pdf"), {"sender": "A"}, 1)

    assert window._ai_batch_done == 1


def test_start_ai_batch_resets_eta_label(window):
    window.ai_eta_label.setText("alter Text")
    window.pdfs = []

    window.start_ai_batch()

    assert window.ai_eta_label.text() == ""
