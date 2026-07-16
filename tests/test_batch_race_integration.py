"""End-to-End-Regressionstest fuer Bug 8 (TODO.md) mit echten QThreads statt nur
direkten on_ai_finished()-Aufrufen.

Deckt zwei Dinge gleichzeitig ab, die beim manuellen Testen mit einer echten
Ordnerwechsel-Race aufgefallen sind:

1. Ergebnisse aus einem durch Ordnerwechsel ueberholten Batch duerfen Zaehler/
   Results des neuen Batches nicht verfaelschen (die eigentliche Bug-8-Faelle).
2. start_ai_batch() darf beim Ordnerwechsel self.threads/self.workers nicht auf
   eine neue leere Liste zuruecksetzen, solange alte Threads noch laufen - das
   liess in CPython durch Refcounting die letzte Python-Referenz auf einen noch
   laufenden QThread fallen und liess Qt hart mit "QThread: Destroyed while
   thread is still running" abstuerzen. Dieser Test waere mit der alten
   Implementierung abgestuerzt (Prozess-Exit), nicht nur fehlgeschlagen.
"""

import time

import fitz
import pytest

from core.ai_analyzer import AIAnalyzer


@pytest.mark.slow
def test_folder_switch_during_running_batch_does_not_corrupt_or_crash(window, tmp_path, monkeypatch):
    folder_a = tmp_path / "folder_a"
    folder_b = tmp_path / "folder_b"
    folder_a.mkdir()
    folder_b.mkdir()

    for i in range(3):
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), f"A{i}")
        doc.save(folder_a / f"a{i}.pdf")
        doc.close()

    for i in range(2):
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), f"B{i}")
        doc.save(folder_b / f"b{i}.pdf")
        doc.close()

    def fake_analyze(text):
        # Ordner A ist "langsam" (haengt im Request), Ordner B deutlich schneller -
        # simuliert die Race: A ist noch nicht fertig, wenn zu B gewechselt wird.
        # B braucht eine kleine, von Null verschiedene Verzoegerung: bei exakt
        # 0s Latenz kann das 'finished'-Signal im selben Event-Loop-Tick wie ein
        # laufendes Repaint eintreffen, was unter der 'offscreen'-QPA-Plattform
        # (nur hier fuer Tests genutzt, nicht im echten App-Betrieb) zu
        # 'QWidget::repaint: Recursive repaint detected'-Abstuerzen fuehren kann -
        # ein Artefakt der Testplattform, kein Bug im Threading-Code selbst.
        if "A" in text:
            time.sleep(0.4)
            return {"sender": "Sender A"}
        time.sleep(0.05)
        return {"sender": "Sender B"}

    monkeypatch.setattr(AIAnalyzer, "analyze", staticmethod(fake_analyze))

    window.load_folder(str(folder_a))
    window.qapp_ref = None  # no-op, haelt nur Referenzen sauber lesbar
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    app.processEvents()

    time.sleep(0.1)  # A-Worker sind gestartet, aber noch nicht fertig (0.4s Delay)
    window.load_folder(str(folder_b))
    app.processEvents()

    deadline = time.time() + 5
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
        if all(not t.isRunning() for t in window.threads) and window._ai_batch_done >= window._ai_batch_total:
            time.sleep(0.6)
            app.processEvents()
            break

    assert window._ai_batch_total == 2
    assert window._ai_batch_done == 2
    assert not [p for p in window.results if p.name.startswith("a")]
    assert {p.name for p in window.results} == {"b0.pdf", "b1.pdf"}
