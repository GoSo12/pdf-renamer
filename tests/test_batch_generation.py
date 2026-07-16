"""Regressionstests fuer den Ordnerwechsel-Race aus TODO.md (Bug 8).

on_ai_finished() bekommt seit dem Fix eine dritte Position, die "generation" des
Batches, aus dem das Ergebnis stammt. Ergebnisse aus einer ueberholten Generation
(z.B. weil der Ordner gewechselt wurde, waehrend die alte Analyse noch im Ollama-
Request haengt) duerfen weder den Fortschrittszaehler noch self.results des
aktuellen Batches veraendern.

Echte QThreads/Ollama-Calls sind hier bewusst nicht involviert - getestet wird nur
die Verwerfungslogik in on_ai_finished() direkt, mit von Hand gesetztem Zustand.
"""

from pathlib import Path


def test_stale_generation_result_is_discarded(window):
    window._batch_generation = 2
    window._ai_batch_total = 3
    window._ai_batch_done = 0
    window.results = {}
    window.pdfs = []

    stale_pdf = Path("/tmp/old_folder/stale.pdf")

    window.on_ai_finished(stale_pdf, {"sender": "Stale"}, 1)

    assert window._ai_batch_done == 0
    assert stale_pdf not in window.results


def test_current_generation_result_is_applied(window):
    window._batch_generation = 2
    window._ai_batch_total = 3
    window._ai_batch_done = 0
    window.results = {}
    window.pdfs = []

    current_pdf = Path("/tmp/current_folder/file.pdf")

    window.on_ai_finished(current_pdf, {"sender": "Current"}, 2)

    assert window._ai_batch_done == 1
    assert window.results[current_pdf]["sender"] == "Current"


def test_start_ai_batch_increments_generation_on_each_call(window):
    first = window._batch_generation

    window.pdfs = []
    window.start_ai_batch()
    second = window._batch_generation

    window.pdfs = []
    window.start_ai_batch()
    third = window._batch_generation

    assert second == first + 1
    assert third == second + 1
