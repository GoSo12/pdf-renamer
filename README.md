# PDF Renamer

## Motivation

Gescannte oder heruntergeladene PDFs — Rechnungen, Verträge, Steuerunterlagen, Kontoauszüge,
Dividendengutschriften — heißen meist `scan0042.pdf` oder `Unbenannt.pdf`. PDF Renamer liest den
Inhalt jeder PDF, schickt den Text an ein **lokal laufendes LLM** (über [Ollama](https://ollama.com))
und schlägt einen sprechenden Dateinamen der Form

```
2026.07.15_Finanzamt_Steuerbescheid.pdf
```

vor, den man vor dem eigentlichen Umbenennen noch bearbeiten kann.

Bewusst **kein Cloud-LLM**: keine laufenden Kosten pro Dokument, und potenziell sensible Inhalte
(Steuer-, Bank-, Vertragsunterlagen) verlassen das eigene Gerät nie.

Es ist als lokales Ein-Personen-Tool gedacht: keine Accounts, keine Authentifizierung, gedacht zum
Ausführen auf dem eigenen Rechner.

## Features

- Ordner rekursiv nach PDFs durchsuchen (case-insensitiv, findet auch `.PDF`) oder einzelne
  Dateien auswählen.
- Automatische Batch-Analyse im Hintergrund (bis zu 3 PDFs parallel, ohne die UI zu blockieren),
  mit Fortschrittsanzeige und laufender Restzeit-Schätzung.
- Für jedes Dokument extrahiert ein lokales LLM (Standard: `qwen3:8b`, konfigurierbar über `.env`)
  strukturiert: Absender, Dokumenttyp, Datum, Titel, Confidence-Score.
- Live-Vorschau der ersten Seite jeder PDF, gecacht — erneutes Anzeigen derselben Datei beim
  Blättern rendert nicht jedes Mal neu.
- Editierbare Felder — der Dateinamensvorschlag wird live aktualisiert, während man Absender,
  Datum oder Titel anpasst.
- Ein Klick (oder Enter) benennt die aktuelle Datei um; Namenskollisionen werden automatisch durch
  Anhängen von `_1`, `_2`, … aufgelöst.
- Navigation zwischen allen PDFs sowie gezielt zwischen bereits analysierten PDFs, sodass man
  während einer laufenden Batch-Analyse schon weiterarbeiten kann.

## Installationsanleitung

Voraussetzungen:

- Python 3.9+
- [Ollama](https://ollama.com) lokal installiert und gestartet, mit dem Modell `qwen3:8b`:
  ```shell
  ollama pull qwen3:8b
  ```

```shell
git clone https://github.com/<dein-user>/pdf-renamer.git
cd pdf-renamer
python3 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Konfiguration (optional)

Standardmäßig wird `qwen3:8b` auf dem lokalen Ollama (`http://localhost:11434`) verwendet. Um ein
anderes Modell oder einen entfernten Ollama-Server zu nutzen, `.env.example` nach `.env` kopieren
und anpassen:

```shell
cp .env.example .env
```

```
OLLAMA_MODEL=qwen3:8b
# OLLAMA_HOST=http://localhost:11434
```

`.env` ist in `.gitignore` und wird nicht committet.

## Starten

```shell
python main.py
```

Es öffnet sich das Hauptfenster. Über **Ordner auswählen** oder **PDFs öffnen** PDFs laden — die
Analyse aller gefundenen Dateien startet automatisch im Hintergrund.

## Bedienung

1. Ordner oder einzelne PDF(s) auswählen.
2. Während die KI-Analyse im Hintergrund läuft, zeigt die linke Seite die Vorschau der aktuellen
   PDF, die rechte Seite die (nach und nach eintreffenden) extrahierten Felder: **Absender**,
   **Dokumenttyp**, **Datum**, **Titel**, dazu einen **Confidence**-Wert.
3. Felder bei Bedarf korrigieren — der Dateinamensvorschlag im unteren Feld aktualisiert sich
   automatisch.
4. **Umbenennen** (oder Enter im Dateinamensfeld) übernimmt den Namen.
5. Mit **← Vorherige** / **Nächste →** durch alle PDFs blättern, mit den Buttons unter
   „Bearbeitete" gezielt zu PDFs springen, für die bereits ein KI-Ergebnis vorliegt.

Schlägt die KI-Analyse für ein Dokument fehl (Ollama nicht erreichbar, Modell nicht geladen,
unlesbares PDF), erscheint eine Fehlermeldung im Confidence-Feld statt leerer Felder ohne
Erklärung.

## Testing

```shell
pip install -r requirements-dev.txt
pytest
```

Deckt die reine Logik ohne laufendes Ollama ab: `FileManager.find_pdfs` (inkl. case-insensitiver
Endungssuche), `normalize_date`, `AIAnalyzer`s JSON-Parsing/Prompt-Kürzung/Modell-Konfiguration
(inkl. gemocktem `chat()`), `PdfReader` gegen synthetische PDFs (leer, korrupt, passwortgeschützt,
übergroße Seite), Dateinamens-/Kollisionslogik, Ordner-Statusmeldungen (fehlend/leer/gefüllt), das
Vorschau-Caching, die Restzeit-Schätzung sowie den Batch-Generation-Schutz gegen
Ordnerwechsel-Races — inklusive eines Integrationstests mit echten `QThread`s
(`tests/test_batch_race_integration.py`). Keine `xfail`-Tests mehr — alle zuvor dokumentierten
Sicherheitsbefunde aus `TODO.md` sind behoben und durch reguläre, grüne Tests abgesichert.

## Projektstruktur

```
main.py                  Einstiegspunkt (python main.py)
gui/main_window.py       UI + Orchestrierung
core/file_manager.py     PDFs im Dateisystem finden
core/pdf_reader.py       Textextraktion + Seiten-Rendering (PyMuPDF)
core/ai_analyzer.py      Prompt-Bau, Ollama-Anfrage, Antwort-Parsing
```

Details zu Datenfluss und Architektur-Entscheidungen: siehe [`DOCUMENTATION.md`](DOCUMENTATION.md).

## Bekannte Einschränkungen

- Nur Deutsch (UI-Text und LLM-Prompt).
- Kein Undo für Umbenennungen — falsch benannte Dateien müssen manuell zurückbenannt werden.
- Kein Cache über Sitzungen hinweg: derselbe Ordner erneut geöffnet bedeutet erneute Analyse aller
  Dateien (die Vorschau-Bilder werden aber innerhalb einer Sitzung gecacht, siehe oben).
- Lokale Ollama-Inferenz ist langsam (~20 s pro Dokument, modell-/hardwareabhängig) — für große
  Ordner entsprechend Geduld einplanen; die UI zeigt eine laufende Restzeit-Schätzung an.

Vollständige, priorisierte Liste offener Punkte inklusive Sicherheits- und
Performance-Befunden: [`TODO.md`](TODO.md).

## Projektdokumentation

- **`TODO.md`** — offene Punkte, inklusive Test-/Sicherheitsbefunden.
- **`DOCUMENTATION.md`** — Architektur und Begründung für Design-Entscheidungen.

## Lizenz

MIT, siehe [`LICENSE`](LICENSE).
