# Dokumentation

## Zweck des Projekts

PDF Renamer ist ein lokales Desktop-Tool (PySide6/Qt) zum Umbenennen gescannter oder
heruntergeladener PDFs — Rechnungen, Verträge, Steuerunterlagen, Kontoauszüge,
Dividendengutschriften usw. — anhand ihres Inhalts. Statt Dateien manuell zu öffnen, den relevanten
Absender/das Datum abzulesen und von Hand umzubenennen, liest das Tool den Text jeder PDF aus,
schickt ihn an ein **lokal laufendes LLM** (Ollama, standardmäßig `qwen3:8b`, per `.env`
konfigurierbar — siehe `.env.example`) und schlägt einen strukturierten Dateinamen der Form

```
YYYY.MM.DD_Absender_Titel.pdf
```

vor, den man vor dem eigentlichen Umbenennen noch bearbeiten kann.

Bewusste Design-Entscheidung: **kein Cloud-LLM.** Ein lokales Ollama-Modell bedeutet keine
laufenden Kosten pro Dokument und — wichtiger — dass potenziell sensible Dokumente (Steuer-,
Bank-, Vertragsunterlagen) das eigene Gerät nie verlassen. Das ist der zentrale Trade-off, den jede
Weiterentwicklung respektieren sollte: alles, was eine Cloud-API ins Spiel bringt, sollte optional
und explizit opt-in sein, nicht der Standardpfad.

## Architektur-Überblick

```
main.py                  Einstiegspunkt: startet QApplication + MainWindow
gui/main_window.py       UI + Orchestrierung (Qt-Fenster, Threads, Signal/Slot-Verdrahtung)
core/file_manager.py     Dateisystem-I/O: PDFs in einem Ordner finden
core/pdf_reader.py       PDF-Zugriff: Textextraktion + Vorschau-Rendering (PyMuPDF/fitz)
core/ai_analyzer.py      LLM-Anbindung: Prompt bauen, Ollama aufrufen, Antwort parsen
```

Klare Trennung nach Verantwortlichkeit: `file_manager` kennt nur das Dateisystem, `pdf_reader` nur
PyMuPDF, `ai_analyzer` nur den Ollama-Request/das Prompt-Format, `gui/main_window` verdrahtet alles
und hält den UI-Zustand. Keines der `core/*`-Module importiert Qt — sie sind isoliert testbar ohne
GUI-Framework oder laufendes Ollama (siehe `TODO.md`, Abschnitt Tests).

## Ablauf einer Nutzungs-Session

1. **Ordner oder einzelne PDFs wählen** (`select_folder()` / `select_pdfs()` in
   `gui/main_window.py`). Bei einem Ordner durchsucht `FileManager.find_pdfs()` diesen rekursiv
   nach Dateien mit der Endung `.pdf` (case-insensitiv, erfasst also auch `.PDF`).
2. **Batch-Analyse startet automatisch** (`start_ai_batch()`): für jede gefundene PDF wird ein
   `AIWorker` erzeugt und auf einen eigenen `QThread` verschoben (`moveToThread`). Es laufen
   maximal `MAX_CONCURRENT_AI_WORKERS = 3` Worker gleichzeitig — eine eigene, in sich geschlossene
   Pending-Queue pro Batch sorgt dafür, dass immer, sobald ein Worker fertig ist, sofort der
   nächste aus der Warteschlange gestartet wird (`start_next()`-Closure).
   - **Warum 3 und nicht „einer pro PDF"?** Ein einzelner lokaler Ollama-Prozess serialisiert
     Anfragen ohnehin; unbegrenzt viele OS-Threads zu erzeugen würde nur Ressourcen verschwenden,
     ohne den Durchsatz zu erhöhen (siehe Code-Kommentar zu Apple-Silicon-Unified-Memory-Bandbreite
     als Flaschenhals).
3. **Pro PDF, im Worker-Thread** (`AIWorker.run`):
   - `PdfReader.extract_text()` liest den reinen Text aller Seiten via PyMuPDF.
   - `AIAnalyzer.analyze()` baut daraus einen deutschen Prompt. Der OCR-Text wird auf
     `MAX_PROMPT_CHARS = 6000` Zeichen gekürzt — aber nicht mehr nur der Anfang: bei zu langem Text
     nimmt `_truncate_for_prompt()` die ersten `PROMPT_HEAD_CHARS = 4500` Zeichen UND die letzten
     1500 Zeichen (mit einer `[... N Zeichen gekürzt ...]`-Markierung dazwischen), damit Inhalte auf
     der letzten Seite (Rechnungssumme, Unterschrift, Schlussdatum) nicht verloren gehen. Der ganze
     OCR-Text steckt in `<<<DOKUMENT_START>>>`/`<<<DOKUMENT_ENDE>>>`-Markierungen mit einer
     expliziten Anweisung, den Inhalt nur als Rohdaten zu behandeln — Abmilderung gegen Prompt
     Injection über präparierte PDFs, siehe `TODO.md`. Aufgerufen wird
     `ollama.Client(timeout=90).chat(model=_resolve_model(), ...)` — Timeout, damit ein hängender
     Ollama-Prozess den Worker nicht für immer blockiert; `_resolve_model()`/`_resolve_host()` lesen
     `OLLAMA_MODEL`/`OLLAMA_HOST` aus der Umgebung (per `python-dotenv` aus einer optionalen `.env`
     geladen, siehe `.env.example`), mit `qwen3:8b`/lokalem Ollama als Default. Die Antwort muss
     **exakt** diesem JSON-Format entsprechen:
     ```json
     {
       "sender": "",
       "document_type": "",
       "date": "",
       "title": "",
       "confidence": 0.0
     }
     ```
   - `AIAnalyzer._extract_json()` parst die Antwort robust: erst direkter `json.loads()`-Versuch,
     dann Entfernen von ```` ```json ```` -Codefences, dann als letzter Fallback ein Regex, der das
     erste `{...}`-Objekt aus umgebendem Fließtext herausschneidet (lokale Modelle halten sich
     erfahrungsgemäß nicht immer an „nur JSON, keine Erklärung").
   - Jede Exception in diesem Ablauf (Ollama nicht erreichbar, Modell nicht gepullt, kaputtes PDF)
     wird abgefangen und als `{"error": str(e)}` über das `finished`-Signal zurückgegeben — der
     Worker crasht nie den Prozess.
4. **Ergebnisse laufen über Qt-Signale zurück auf den GUI-Thread** (`worker.finished` →
   `on_ai_finished`). Dort werden sie in `self.results` (ein Dict, Schlüssel = `Path`-Objekt der
   PDF) abgelegt, der Fortschrittsbalken aktualisiert, und — falls die gerade fertig gewordene PDF
   zufällig die aktuell angezeigte ist — sofort in die Eingabefelder übernommen
   (`apply_ai_result()`). Gleichzeitig aktualisiert `on_ai_finished()` eine Restzeit-Schätzung
   (`ai_eta_label`): aus der bisher verstrichenen Wanduhrzeit seit `start_ai_batch()`
   (`_batch_start_time`) geteilt durch die Anzahl fertiger Dateien ergibt sich ein
   Durchschnittswert pro Datei, hochgerechnet auf die verbleibenden Dateien
   (`format_duration()` fürs Anzeigeformat). Da diese Rate die tatsächliche Wanduhrzeit misst,
   berücksichtigt sie implizit die Parallelität der `MAX_CONCURRENT_AI_WORKERS` Worker, ohne sie
   separat herausrechnen zu müssen.
5. **Linke Seite: Vorschau.** `show_current_pdf()` fragt zunächst `_get_cached_pixmap()` ab: ein
   pfad- und mtime-gekeytes `OrderedDict` (`self._preview_cache`, gedeckelt auf
   `PREVIEW_CACHE_MAX_ENTRIES = 30` Einträge, LRU-Verdrängung) mit bereits gerenderten `QPixmap`s.
   Nur bei einem Cache-Miss ruft es `PdfReader.render_first_page()` auf, das die erste Seite mit
   PyMuPDF rendert, standardmäßig bei 3-fachem Zoom — der Zoomfaktor wird aber an
   `MAX_PREVIEW_DIMENSION = 4000` px (längere Seitenkante) gedeckelt, damit eine PDF mit
   pathologisch großer Seite (der Standard erlaubt bis zu 14400×14400pt) nicht zu einem
   mehrere-Gigabyte-großen Rohpuffer im GUI-Thread führt (siehe `TODO.md`). Für alle gängigen
   Papierformate (Letter, A4, Legal, A3) ändert das nichts am bisherigen 3x-Zoom. Das Ergebnis wird
   als PNG zurückgegeben, in ein `QPixmap` geladen, gecacht und skaliert ins Vorschau-Label
   eingepasst. Läuft synchron im GUI-Thread (kein Worker) — für normal große PDF-Seiten kein
   spürbares Problem, und dank Caching entfällt erneutes Rendern beim Hin- und Herblättern
   innerhalb derselben Sitzung.
6. **Rechte Seite: Editierbare Felder.** Absender, Dokumenttyp, Datum, Titel sind normale
   `QLineEdit`s, vorbefüllt aus dem KI-Ergebnis, aber frei überschreibbar. Jede Änderung an
   Absender/Datum/Titel löst `update_filename()` aus, das über `build_filename_from_gui()` live
   einen neuen Dateinamensvorschlag zusammensetzt (Reihenfolge: Datum, Absender, Titel, jeweils
   durch `_` getrennt; Leerzeichen werden zu `_`, `/` wird entfernt).
7. **Umbenennen** (`rename_current_pdf()`): liest den finalen Text aus dem Dateinamen-Feld,
   erzwingt die `.pdf`-Endung, löst Namenskollisionen über `get_unique_path()` auf (hängt `_1`,
   `_2`, … an, solange die Zieldatei schon existiert) und führt `os.rename()` aus. Die
   umbenannte Datei wird aus `self.pdfs` und `self.results` entfernt, die Ansicht springt zur
   nächsten PDF.
8. **Navigation**: „Vorherige"/„Nächste" bewegt den Index um eins; „Vorherige/Nächste bearbeitete"
   springt gezielt zur nächsten PDF, für die bereits ein KI-Ergebnis in `self.results` vorliegt
   (nützlich, um während einer noch laufenden Batch-Analyse schon mit den fertigen Dokumenten
   weiterzuarbeiten).

## `normalize_date()`

Freistehende Funktion in `gui/main_window.py`. Nimmt das vom LLM gelieferte Datum (Format ist nicht
garantiert) und versucht es nacheinander gegen `%d.%m.%Y`, `%Y-%m-%d`, `%Y.%m.%d` zu parsen; das
erste passende Format gewinnt und wird auf `%Y.%m.%d` normalisiert. Leerer String, `None`,
ungültige Kalenderdaten (z. B. 31. Februar) oder ein nicht erkanntes Format fallen alle auf
`"0000.00.00"` zurück — bewusst ein auffälliger Platzhalter statt eines stillen leeren Strings, so
dass ein fehlendes Datum im Dateinamen sichtbar bleibt und nicht einfach verschluckt wird.

## Nebenläufigkeit & Lifecycle

- Jeder `AIWorker` lebt auf einem eigenen `QThread`; `finished` ist mit `thread.quit()` und
  `worker.deleteLater()`/`thread.deleteLater()` verbunden, sodass abgeschlossene Threads sich
  selbst aufräumen. `MainWindow.threads`/`.workers` werden dabei nie pauschal zurückgesetzt,
  sondern jeder Thread entfernt sich erst über sein eigenes `finished`-Signal aus der Liste, sobald
  er wirklich beendet ist — ein pauschales Zurücksetzen würde in CPython per Refcounting sofort die
  letzte Python-Referenz auf einen noch laufenden `QThread` fallen lassen und Qt hart abstürzen
  lassen (`QThread: Destroyed while thread is still running`).
- `core/pdf_reader.py` schützt alle `fitz`-Zugriffe mit einem prozessweiten `threading.Lock()`:
  die Vorschau wird synchron im GUI-Hauptthread gerendert, während gleichzeitig bis zu drei
  `AIWorker`-Threads Text aus (ggf. anderen) PDFs extrahieren — PyMuPDF ist für solche parallelen
  Zugriffe nicht garantiert sicher.
- `closeEvent()` versucht beim Schließen des Fensters, noch laufende Threads sauber zu beenden
  (`thread.quit()`), gibt ihnen 200 ms Zeit (`thread.wait(200)`) und greift danach hart zu
  `thread.terminate()` — nötig, weil `run()` synchron auf dem blockierenden Ollama-Request wartet
  und `quit()` allein erst *nach* dessen Rückkehr wirken würde.
- Ein Ordnerwechsel während einer laufenden Batch-Analyse bricht die bereits gestarteten Worker des
  alten Batches *nicht* ab (sie hängen ggf. synchron im Ollama-Request und lassen sich nicht von
  außen unterbrechen) — sie laufen im Hintergrund zu Ende. Damit ihre verspäteten Ergebnisse dann
  nicht den Fortschrittszähler oder `self.results` des inzwischen gestarteten *neuen* Batches
  verfälschen, bekommt jeder `start_ai_batch()`-Aufruf eine fortlaufende `_batch_generation`-Nummer;
  `on_ai_finished()` prüft diese Nummer und verwirft Ergebnisse aus einer bereits überholten
  Generation.

## Bekannte Einschränkungen / bewusste Kompromisse (Zusammenfassung)

- **Nur Deutsch**, sowohl UI-Text als auch der an das LLM geschickte Prompt — kein
  Internationalisierungs-Mechanismus vorgesehen; das Tool ist für den persönlichen, deutschsprachigen
  Dokumentenordner des Autors gebaut, nicht als generisches Mehrsprachen-Produkt (deutschsprachige
  Rechnungsformate, Kontoauszüge klassischer deutscher Banken usw.).
- **Lokales LLM statt Cloud-API**: langsamer (siehe `TODO.md`, ~21 s pro Dokument im Test) und
  qualitativ von der Modellwahl abhängig (Standard `qwen3:8b`, per `OLLAMA_MODEL` in `.env`
  konfigurierbar), dafür ohne laufende Kosten und ohne Dritt-Server-Kontakt für sensible Inhalte.
- **Kein Undo für Umbenennungen**: eine falsch angewendete KI-Vorschlag-Umbenennung muss aktuell
  manuell rückgängig gemacht werden (Datei suchen, zurückbenennen).
- **Kein persistenter Ergebnis-Cache über Sitzungen hinweg**: wird derselbe Ordner erneut geöffnet,
  werden alle PDFs erneut von der KI analysiert — es gibt keine Zwischenspeicherung von KI-Ergebnissen
  keyed auf Dateipfad/-hash. (Die gerenderten Vorschau-*Bilder* werden dagegen innerhalb einer
  laufenden Sitzung gecacht, siehe `_get_cached_pixmap()` oben — das ist ein reiner
  Rendering-Cache, kein KI-Ergebnis-Cache.)
- **`category`-Feld existiert im Code, ist aber auskommentiert** (`gui/main_window.py`,
  `#self.category_edit`) — offenbar ein zurückgestelltes Feature, kein aktiver Teil des Flows.

## Abhängigkeiten (Kern)

| Paket | Zweck |
|---|---|
| `PySide6` | Qt-GUI-Framework |
| `PyMuPDF` (`fitz`) | PDF-Textextraktion + Seiten-Rendering |
| `ollama` | Python-Client für die lokale Ollama-REST-API |
| `python-dotenv` | Lädt `OLLAMA_MODEL`/`OLLAMA_HOST` aus einer optionalen `.env` (siehe `.env.example`) |

Vollständige, versionsgepinnte Liste in `requirements.txt`.
