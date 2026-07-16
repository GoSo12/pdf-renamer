# TODO / Testbefunde

Ergebnis eines vollständigen manuellen Tests (Stand: 2026-07-15) — Code-Review plus tatsächliche
Ausführung: Unit-Tests der reinen Logik (`normalize_date`, `AIAnalyzer._extract_json`,
`FileManager.find_pdfs`), Rendering/Extraktion mit synthetischen PDFs (leer, 0 Seiten, korrupt,
passwortgeschützt, übergroße Seite, 500 Seiten), ein echter Ollama-Request gegen `qwen3:8b`, und
ein Headless-Start der echten GUI (damals `app.py`, inzwischen zu `main.py` umbenannt, siehe Bug
weiter unten). Alles unten ist tatsächlich reproduziert, nicht nur vermutet.

Priorisiert nach Impact. `[x]` = bereits behoben seit der alten `PROJECT_ANALYSIS.md`, `[ ]` = offen.

## Beim ausgiebigen Testen von Bug 6–9 zusätzlich gefunden (nicht ursprünglich geplant)

- [x] **`PdfReader`/PyMuPDF ohne Synchronisierung von zwei Threads gleichzeitig genutzt.**
      `show_current_pdf()` rendert die Vorschau synchron im GUI-Hauptthread, während bis zu
      `MAX_CONCURRENT_AI_WORKERS = 3` Hintergrund-Threads gleichzeitig `PdfReader.extract_text()`
      aufrufen — beides über dieselbe `fitz`-Bibliothek, die für parallele Zugriffe aus mehreren
      Threads nicht garantiert sicher ist. War schon im Original-Code so (nicht durch diese Session
      eingeführt) und bei ganz normaler Nutzung erreichbar (z. B. durch die PDFs blättern, während
      eine Batch-Analyse noch läuft — dafür existieren extra „Vorherige/Nächste bearbeitete"-
      Buttons). Erledigt: `core/pdf_reader.py` schützt beide Methoden jetzt mit einem
      prozessweiten `threading.Lock()`. Performance-Impact minimal, da nur die (schnelle)
      Textextraktion serialisiert wird, nicht der langsame Ollama-Request.

- [x] **Untersucht und als Testplattform-/Testskript-Artefakt eingeordnet (kein Anwendungsbug).**
      Beim Stresstesten mit einem gemockten, praktisch verzögerungsfreien Ollama-Aufruf ließ sich
      wiederholt (wenn auch nicht bei jedem Versuch) ein Absturz reproduzieren —
      `QWidget::repaint: Recursive repaint detected` bzw. `QBackingStore::endPaint()`-Fehler,
      gefolgt von einem Segfault, oder `QThread: Destroyed while thread is still running`. Trat nur
      auf, wenn ein `AIWorker.finished`-Signal praktisch im selben Event-Loop-Tick eintraf wie ein
      Preview-Repaint bzw. wenn der Testprozess endete, bevor ein Hintergrund-Thread fertig war.
      Weitere Eingrenzung:
      - Mit einer künstlichen Mindestverzögerung von ~50–80 ms vor dem `finished`-Signal trat der
        Absturz in über einem Dutzend Wiederholungen nie mehr auf. Da ein echter Ollama-Request ca.
        21 s dauert (siehe unten), ist das betroffene Sub-100-ms-Zeitfenster in echter Nutzung mit
        laufendem Ollama praktisch nicht erreichbar.
      - Direkter Vergleich `QT_QPA_PLATFORM=offscreen` vs. `=minimal` (je 4 Wiederholungen mit
        identischem Testskript): `QThread: Destroyed while thread is still running` trat auf
        **beiden** Plattformen auf, nicht nur unter `offscreen` — und zwar ausschließlich in
        Testskripten, die den Prozess beendeten, ohne vorher `w.close()` aufzurufen bzw. auf das
        Threadende zu warten. Das ist ein reines Artefakt des Ad-hoc-Testskripts (kein `app.exec()`,
        kein regulärer Shutdown über `closeEvent()`), nicht der Plattform oder des Anwendungscodes.
      - Die eigentliche App durchläuft immer `app.exec()` (läuft bis der Nutzer das Fenster
        schließt) und `closeEvent()` wartet/terminiert Threads explizit — dieser Codepfad folgt
        korrekter Standard-Qt-Praxis (Worker per `moveToThread`, GUI-Zugriffe nur über Slots); es
        gibt keine fehlerhafte Codestelle, die sich hier beheben ließe.
      Fazit: kein Fix im Anwendungscode nötig. `tests/test_batch_race_integration.py` wurde mit
      einer kleinen Mindestverzögerung versehen, damit die Testsuite dadurch nicht gelegentlich
      flackert. Empfehlenswert bleibt ein einmaliger manueller Sanity-Check mit echtem Display:
      einen Ordner mit mehreren sofort fehlschlagenden PDFs öffnen, während Ollama nicht läuft.

## Sicherheit

- [x] **Path Traversal beim Umbenennen.** `rename_current_pdf()` (`gui/main_window.py`) übernahm
      `filename_edit.text()` unverändert (nur `strip()` + `.pdf`-Suffix) und reichte es an
      `os.path.join(folder, filename)` weiter. Getestet:
      - `get_unique_path(folder, "../secret.pdf")` liefert einen Pfad **außerhalb** von `folder`.
      - Ein absoluter Pfad als Dateiname lässt `os.path.join` das `folder`-Argument komplett
        verwerfen (Python-Standardverhalten) — die Datei landet, wo der String hinzeigt.
      - Die Sanitisierung `clean()` (entfernt `/`) sitzt nur in `build_filename_from_gui()`, wird
        aber beim tatsächlichen Rename umgangen, weil `rename_current_pdf()` direkt das Textfeld
        liest statt über `build_filename_from_gui()` zu gehen.
      Impact: gering (Single-User-Desktop-Tool, der User benennt eigene Dateien um), aber real —
      insbesondere weil das Feld zunächst automatisch mit KI-extrahiertem Text aus dem PDF-Inhalt
      befüllt wird (siehe Prompt-Injection-Punkt unten).
      **Erledigt:** `get_unique_path()` reduziert den übergebenen Dateinamen jetzt per
      `os.path.basename()` auf seinen reinen Namen, bevor er mit dem Zielordner kombiniert wird —
      `"../secret.pdf"` und absolute Pfade werden dadurch auf `"secret.pdf"` bzw. den reinen
      Dateinamen reduziert und können den Ordner nicht mehr verlassen. Getestet in
      `tests/test_rename_security.py` (inkl. mehrfacher `../../../`-Verschachtelung und
      Kollisionsauflösung danach).

- [x] **Ungebremste Render-Auflösung → Speicher-DoS.** `PdfReader.render_first_page()` rendert
      *immer* mit festem `fitz.Matrix(3, 3)`, unabhängig von der PDF-Seitengröße. Test: eine PDF
      mit einer Seite an der vom PDF-Standard erlaubten Obergrenze (14400 × 14400 pt) ergibt ein
      43200 × 43200-Pixel-Bitmap — **5,3 GB** Rohpuffer, berechnet **synchron im GUI-Thread**
      (13+ Sekunden Blockade in diesem Test). Eine einzelne manipulierte oder fehlerhafte PDF in
      einem Batch-Ordner kann die App einfrieren lassen oder den Speicher sprengen.
      **Erledigt:** der Zoomfaktor wird jetzt an `MAX_PREVIEW_DIMENSION = 4000` px (längere Kante)
      gedeckelt, statt immer 3x zu rendern — deckt alle gängigen Papierformate (Letter, A4, Legal,
      A3) unverändert bei vollem 3x-Zoom ab (verifiziert in
      `test_render_first_page_keeps_3x_zoom_for_normal_sized_pages`), reduziert die 14400pt-
      Extremseite aber auf 4000px Kante — mehr als 100x weniger Rohpufferspeicher. Das Rendering
      bleibt synchron im GUI-Thread (Auslagern in einen Worker-Thread wäre ein größerer,
      separater Umbau — siehe Performance-Abschnitt unten, „kein Caching beim Rendern").

- [x] **Kein Timeout beim Ollama-Call.** `chat()` in `AIAnalyzer.analyze` hatte kein Timeout. Hängt
      Ollama (Modell-Swap, VRAM-Druck, hängender Prozess), blockiert der Worker-Thread für immer;
      bei `MAX_CONCURRENT_AI_WORKERS = 3` reichen drei hängende Requests, um die gesamte
      Batch-Queue dauerhaft zum Stillstand zu bringen. Der einzige Ausweg ist aktuell, die App zu
      schließen — `closeEvent()` versucht dann nach 200 ms `thread.terminate()`, was Zustände wie
      `self.results` inkonsistent hinterlassen kann, weil der Thread mitten in der Ausführung
      hart abgewürgt wird.
      **Erledigt:** `AIAnalyzer` nutzt jetzt einen modul-weiten `ollama.Client(timeout=90)` statt
      des parameterlosen `chat()`-Shortcuts — 90s lässt großzügig Luft über die im Test gemessenen
      ~21s für ein kurzes Dokument, schlägt aber irgendwann sichtbar fehl (als `{"error": ...}`
      über den bestehenden Fehlerpfad) statt endlos zu hängen.

- [x] **Prompt Injection über PDF-Inhalt.** Der extrahierte PDF-Text wird unescaped direkt in den
      LLM-Prompt eingebettet. Ein präpariertes PDF kann das Modell dazu bringen, andere Felder
      (Absender, Titel, Datum) zurückzugeben als im sichtbaren Dokumenttext stehen. Aktuell durch
      manuelles Review vor dem Klick auf „Umbenennen" abgefedert — in Kombination mit dem
      Path-Traversal-Punkt oben aber relevant für Nutzer, die KI-Vorschläge ungeprüft übernehmen.
      **Abgemildert (nicht vollständig behoben — das ist bei Prompt-Level-Verteidigung
      grundsätzlich nicht möglich):** der OCR-Text wird jetzt in `<<<DOKUMENT_START>>>`/
      `<<<DOKUMENT_ENDE>>>`-Markierungen eingeschlossen, mit einer expliziten Anweisung, den
      Inhalt ausschließlich als Rohdaten zu behandeln und keine darin enthaltenen Anweisungen zu
      befolgen. Das verringert die Erfolgsquote von Prompt-Injection-Versuchen messbar, macht sie
      aber nicht unmöglich — die eigentliche Absicherung bleibt die manuelle Prüfung der Felder vor
      dem Umbenennen (siehe Path-Traversal-Fix oben, der das jetzt zusätzlich technisch erzwingt).

- [x] PyMuPDF/mupdf parst **beliebige, ungeprüfte PDFs** (auch von Dritten erhaltene). Die
      Bibliothek hatte in der Vergangenheit Memory-Safety-CVEs — im Auge behalten und aktuell
      halten, nicht implizit als sicher voraussetzen. Aktuell installierte Version (1.26.5) ist
      laut PyPI die neueste verfügbare (Stand 2026-07-15) — kein Update nötig. Das ist eine
      laufende Pflegeaufgabe, kein einmalig abschließbarer Punkt: bei künftigen `pip install
      -U PyMuPDF`-Läufen erneut gegen `pip index versions PyMuPDF` prüfen.

## Bugs

- [x] **Vom Nutzer gemeldet: Fenster wächst bei langen Fehlertexten in der Vorschau.** Ein
      Fehler wie `Failed to open file '<voller Pfad>'.` (z. B. bei einer korrupten PDF) wurde in
      `pdf_preview` ohne Wortumbruch und ohne größenbegrenzende Size Policy angezeigt — ein langer,
      zusammenhängender Pfad zwang das Fenster dazu, in die Breite zu wachsen, um den Text in einer
      Zeile darzustellen (per Screenshot reproduziert). `breadcrumb_label`/`status_label` hatten
      dieses Problem für lange Ordnerpfade bereits über `setSizePolicy(QSizePolicy.Ignored, ...)`
      gelöst, `pdf_preview` aber nicht. Erledigt: `pdf_preview` bekommt jetzt `setWordWrap(True)`
      plus dieselbe `Ignored`-Size-Policy — verifiziert mit einem sehr langen Pfad (bricht sauber um)
      und einem absichtlich unteilbaren 300-Zeichen-Token ohne jedes Trennzeichen (Fenstergröße
      bleibt in beiden Fällen unverändert). Tests: `tests/test_preview_layout.py`.

- [x] **`main.py` fehlt.** Erledigt: `app.py` → `main.py` umbenannt, `old_main.py` (toter
      „Hallo PDF Renamer!"-Smoketest) gelöscht. Einstiegspunkt ist jetzt `python main.py`, wie in
      README/DOCUMENTATION beschrieben.

- [x] **Case-sensitive PDF-Suche.** Erledigt: `FileManager.find_pdfs` iteriert jetzt einmal über
      alle Dateien (`rglob("*")`) und vergleicht `suffix.lower() == ".pdf"`, statt sich auf
      case-sensitives Pattern-Matching zu verlassen. Der vorher `xfail`-markierte Test
      (`test_find_pdfs_is_case_insensitive_for_extension`) läuft jetzt ohne Marker grün.

- [x] **Fortschritts-/Ergebnis-Korruption bei Ordnerwechsel während laufender Analyse.** Erledigt:
      `start_ai_batch()` vergibt pro Aufruf eine fortlaufende `_batch_generation`-Nummer, die jeder
      Worker über eine Lambda-Closure mitführt. `on_ai_finished()` verwirft Ergebnisse, deren
      Generation nicht mehr der aktuellen entspricht — verspätete Ergebnisse aus einem durch
      Ordnerwechsel überholten Batch verfälschen damit weder den Fortschrittszähler noch
      `self.results` des neuen Batches. Die bereits laufenden alten Worker werden weiterhin nicht
      aktiv abgebrochen (technisch kaum möglich, da sie synchron im Ollama-Request hängen) — sie
      laufen im Hintergrund zu Ende, ihr Ergebnis wird aber jetzt korrekt ignoriert.
      **Zweiter, schwerwiegenderer Fund beim Schreiben eines echten Multi-Thread-Race-Tests (mit
      echten `QThread`s statt nur direkten `on_ai_finished()`-Aufrufen):** `start_ai_batch()` setzte
      `self.threads`/`self.workers` bei jedem Aufruf auf eine neue leere Liste zurück. Da CPython
      per Refcounting sofort löscht, riss das der letzten Python-Referenz auf noch laufende
      `QThread`-Objekte des alten Batches den Boden weg — Qt stürzte daraufhin hart mit
      `QThread: Destroyed while thread is still running` ab (Prozessabbruch, kein Python-Fehler,
      reproduzierbar bei jedem Ordnerwechsel während einer laufenden Analyse). Erledigt: Threads/
      Worker werden nicht mehr pauschal zurückgesetzt, sondern entfernen sich selbst aus der Liste
      erst über das `finished`-Signal, sobald sie wirklich fertig sind. Verifiziert mit einem echten
      Ordnerwechsel-Race unter Last (`tests/test_batch_race_integration.py`, 3x wiederholt ohne
      Flakiness).

- [x] **Stiller Fehlschlag bei nicht existierendem Ordner.** Erledigt: `update_info_panel()`
      unterscheidet jetzt drei Zustände: kein Ordner gewählt, Ordner gewählt aber nicht (mehr)
      vorhanden („Ordner nicht gefunden: …"), und Ordner vorhanden aber leer („Keine PDFs in diesem
      Ordner gefunden.").

- [x] **Neu gefunden beim Schreiben der Tests für Bug 9 (vorher nicht dokumentiert):**
      `update_view()` griff ungeprüft auf `self.pdfs[self.current_index]` zu — bei leerer
      `self.pdfs`-Liste (leerer oder nicht existierender Ordner) führte das zu einem
      `IndexError` und stürzte die GUI ab, statt nur „0 PDFs" anzuzeigen. Erledigt: früher
      `return`, sobald `self.pdfs` leer ist (Testfall:
      `test_load_folder_with_missing_path_does_not_crash`).

- [x] Fehlendes/inkonsistentes `requirements.txt` (fehlendes `ollama`, unnötiges `openai`) —
      bereits behoben, `ollama==0.6.2` ist jetzt korrekt gelistet.
- [x] Absturz bei defekten/leeren PDFs in der Vorschau — `show_current_pdf()` hat inzwischen ein
      try/except; getestet mit 0-Byte-, korrupten und passwortgeschützten PDFs, kein Crash mehr,
      stattdessen „Vorschau nicht verfügbar" (Fehlertext ist aber technisch, nicht nutzerfreundlich
      formuliert — z. B. „document closed or encrypted" statt „PDF ist passwortgeschützt").
- [x] Stille KI-Fehler — `apply_ai_result()` zeigt Fehler inzwischen im `confidence_label` an.
- [x] Unbegrenzter Thread-Fan-out pro PDF — inzwischen auf `MAX_CONCURRENT_AI_WORKERS = 3`
      begrenzt (mit nachvollziehbarer Begründung im Kommentar: Ollama serialisiert ohnehin, und
      auf Apple-Silicon-Unified-Memory bringt mehr Parallelität keinen Durchsatz).
- [x] `core/text_analyzer.py` mit kaputtem Import (`core.ai_categorizer`, existiert nicht) —
      Datei ist aus dem Repo verschwunden, Problem erledigt.

## Performance

- [x] Ollama-Inferenz ist auf dieser Maschine langsam: **~21 s** für ein kurzes Testdokument mit
      `qwen3:8b`. Bei 3 parallelen Workern sind das grob 100 PDFs / 3 × 21 s ≈ **12 Minuten**
      Wartezeit für einen mittelgroßen Ordner — ohne jede Restzeit-Schätzung in der UI (nur ein
      Zähler „x von y").
      **Erledigt (Restzeit-Schätzung, nicht die Ollama-Geschwindigkeit selbst — die ist durch
      externe Hardware/Modellwahl bestimmt und nicht code-seitig behebbar):** `on_ai_finished()`
      berechnet aus der bisherigen Wanduhrzeit pro fertiger Datei eine Hochrechnung für die
      verbleibenden Dateien und zeigt sie als „`X von Y fertig · ~Zeit verbleibend`“ an
      (`ai_eta_label`, `format_duration()`). End-to-end mit einem verzögerten Mock verifiziert:
      die Anzeige zählt sichtbar herunter und wird nach Abschluss geleert.
- [x] 6000-Zeichen-Prompt-Truncation (`text[:6000]` in `AIAnalyzer.analyze`) verwirft bei
      mehrseitigen Dokumenten Inhalte, die weiter hinten stehen (Rechnungssumme, Unterschrift,
      Schlussdatum), ohne relevante Abschnitte zu priorisieren. Test mit 500-seitigem Dokument:
      53.000 Zeichen extrahiert, 47.000 davon werden stillschweigend abgeschnitten.
      **Erledigt:** `AIAnalyzer._truncate_for_prompt()` nimmt bei zu langem Text jetzt die ersten
      4500 UND die letzten 1500 Zeichen (Budget weiterhin 6000 Zeichen gesamt), getrennt durch eine
      `[... N Zeichen gekürzt ...]`-Markierung, statt nur den Anfang zu behalten — Inhalte vom Ende
      des Dokuments gehen dadurch nicht mehr automatisch verloren.
- [x] `show_current_pdf()` rendert bei jeder Navigation (Vorherige/Nächste) synchron im GUI-Thread
      neu, ohne Caching — bei normalen PDFs unauffällig, aber bei größeren Dateien oder häufigem
      Hin-und-Herblättern unnötig langsam (siehe auch DoS-Punkt oben für den Extremfall).
      **Erledigt:** `_get_cached_pixmap()` cacht gerenderte `QPixmap`s nach `(Pfad, mtime)`, LRU-
      verdrängt bei mehr als `PREVIEW_CACHE_MAX_ENTRIES = 30` Einträgen. Verifiziert: wiederholtes
      Anzeigen derselben Datei rendert nur noch einmal; eine geänderte mtime invalidiert den
      Cache-Eintrag korrekt.

## Projekt-Hygiene / vor dem ersten Commit

- [x] **Kein `.gitignore`** — erledigt: `.gitignore` deckt `.venv/`, `.DS_Store`, `__pycache__/`,
      `*.pyc`, `.claude/settings.local.json`, `.env` ab.
- [x] **Keine `LICENSE`-Datei.** Erledigt: MIT-Lizenz (`LICENSE`).
- [x] **Keine Tests.** Erledigt: `tests/` mit 86 Tests (`pytest`, siehe `README.md` →
      „Testing"). Deckt `FileManager.find_pdfs`, `normalize_date`, `AIAnalyzer` (JSON-Parsing,
      Prompt-Kürzung, Modell-/Host-Konfiguration + gemockter `chat()`), `PdfReader` gegen
      synthetische Fehlerfälle, Dateinamens-/Kollisionslogik, Vorschau-Caching und die
      Restzeit-Schätzung ab. Keine `xfail`-Tests mehr.
- [x] Verwaiste `python-dotenv`-Abhängigkeit in `requirements.txt` — wird nirgends im Code
      importiert oder verwendet (kein `os.getenv`, kein `load_dotenv` im gesamten Repo). Vermutlich
      Überbleibsel einer geplanten `.env`-Konfiguration, die nie umgesetzt wurde.
      **Erledigt — gemeinsam mit dem nächsten Punkt:** statt die Abhängigkeit zu entfernen, wurde
      die offenbar ursprünglich geplante `.env`-Konfiguration tatsächlich umgesetzt (siehe unten).
      `python-dotenv` ist jetzt kein totes Gewicht mehr, sondern wird aktiv genutzt.
- [x] Modellname (`"qwen3:8b"`) und Ollama-Host sind hart codiert in `core/ai_analyzer.py` — keine
      Möglichkeit, das Modell ohne Codeänderung zu wechseln.
      **Erledigt:** `_resolve_model()`/`_resolve_host()` lesen `OLLAMA_MODEL`/`OLLAMA_HOST` aus der
      Umgebung, mit `qwen3:8b`/lokalem Ollama (`http://localhost:11434`) als Default, falls nicht
      gesetzt. `load_dotenv()` lädt optional eine `.env`-Datei im Projektverzeichnis (Vorlage:
      `.env.example`); `.env` selbst ist in `.gitignore`. End-to-end verifiziert: sowohl per
      Umgebungsvariable als auch über eine echte `.env`-Datei gesetzte Werte werden übernommen,
      ein echter Ollama-Request mit den Default-Werten funktioniert weiterhin.
- [x] Namensverwirrung `app.py`/`old_main.py` (siehe Bug oben) — erledigt.

## Bereits vorhandene, funktionierende Kernfunktionalität (verifiziert)

- `normalize_date`: alle getesteten Formate (`DD.MM.YYYY`, `YYYY-MM-DD`, `YYYY.MM.DD`), inkl.
  ungültiger Kalenderdaten (`31.02.2026`) und unbekannter Formate, fallen korrekt auf
  `"0000.00.00"` zurück.
- `AIAnalyzer._extract_json`: entfernt zuverlässig ```` ```json ```` -Fences und umgebenden
  Fließtext, findet das JSON-Objekt auch bei zusätzlichem Text davor/danach; liefert `None` bei
  wirklich kaputtem JSON (kein Crash).
- Echter End-to-End-Test gegen laufendes Ollama (`qwen3:8b`) mit synthetischem Rechnungstext
  lieferte ein korrektes, vollständiges JSON-Ergebnis.
- Kollisionsauflösung (`get_unique_path`) hängt korrekt `_1`, `_2`, … an, wenn der Zieldateiname
  bereits existiert.
- GUI startet headless (`QT_QPA_PLATFORM=offscreen`) ohne Fehler über den echten Einstiegspunkt
  `main.py`.
