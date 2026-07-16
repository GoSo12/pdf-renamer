# PDF Renamer — Project Analysis

## What it does

A PySide6 desktop app for renaming scanned/downloaded PDFs (invoices, contracts,
tax documents, bank statements, dividend notices, etc.) based on their content,
in German.

Workflow:
1. User picks a folder (or individual PDFs) via `gui/main_window.py`.
2. `core/file_manager.py` finds all `*.pdf` files recursively (`Path.rglob`).
3. For every PDF, a background `QThread` (`AIWorker`) runs:
   - `core/pdf_reader.py` extracts raw text via PyMuPDF (`fitz`).
   - `core/ai_analyzer.py` sends the text (first 6000 chars) to a **local
     Ollama model** (`qwen3:8b`) with a German prompt asking for structured
     JSON: sender, recipient, document type, category, date, title, amount,
     invoice/contract/customer number, summary, keywords, confidence.
4. Results land back on the GUI thread via Qt signals and populate editable
   fields (sender, document type, date, title).
5. `build_filename_from_gui()` composes a suggested filename:
   `YYYY.MM.DD_Sender_Title.pdf`, live-updated as the user edits any field.
6. `rename_current_pdf()` renames the file on disk, resolving collisions via
   `get_unique_path()` (appends `_1`, `_2`, …).
7. Left pane shows a rendered preview of the PDF's first page
   (`PdfReader.render_first_page`, 3x scale via `fitz.Matrix`).

`main.py` is the real entry point (`python main.py`). `app.py` is a leftover
"Hello World" PySide6 smoke test — not part of the app flow.

## Architecture notes

- Clean separation of concerns: `file_manager` (I/O), `pdf_reader` (extraction/
  rendering), `ai_analyzer` (LLM call), `gui/main_window` (UI + orchestration).
- Batch analysis is parallelized with one `QThread`/`AIWorker` per PDF, so the
  UI stays responsive while the whole folder is being analyzed in the
  background — a good instinct for a Qt app.
- Uses a local LLM (Ollama) rather than a cloud API — no per-document cost,
  keeps potentially sensitive documents (tax, bank, contracts) off third-party
  servers. That's a deliberate and reasonable privacy trade-off, worth
  preserving in any refactor.

## Bugs / inconsistencies found

1. **Dead, broken module**: `core/text_analyzer.py` imports
   `core.ai_categorizer.AICategorizer`, which does not exist anywhere in the
   repo. `TextAnalyzer` itself is never imported by `main_window.py` (which
   uses `AIAnalyzer` directly), so this doesn't crash the running app today —
   but it's broken dead code that will blow up the moment anyone wires it in
   or writes a test that imports it.
2. **Stale/wrong dependency list**: `requirements.txt` lists `openai` (unused
   anywhere in the code) but not `ollama` (imported in `core/ai_analyzer.py`
   and actually installed in `.venv`). Anyone doing a fresh
   `pip install -r requirements.txt` will get an ImportError on first run.
3. **Silent AI failures**: `AIWorker.run` catches exceptions and emits
   `{"error": str(e)}`, but `apply_ai_result()` just `return`s early when
   `"error" in info` — the user sees blank fields with zero indication that
   Ollama is unreachable, the model isn't pulled, or the JSON parse failed.
   Same for `AIAnalyzer.analyze()`'s own `JSONDecodeError` path, which prints
   to console but returns `None` with no UI surfacing.
4. **Fragile JSON parsing**: local LLMs frequently wrap output in ```` ```json ````
   fences or add stray text even when told not to. `json.loads(answer)` has no
   fallback (e.g. regex-extract the outermost `{...}`), so a very common local-model
   quirk silently produces zero results per document.
5. **Unbounded thread fan-out**: `start_ai_batch()` spawns one `QThread` per
   PDF with no concurrency cap. For a folder with hundreds of PDFs this
   creates hundreds of OS threads that all queue on the same local Ollama
   process anyway (which serializes requests) — wasted resources, and a real
   risk of hitting OS thread limits on large folders.
6. **No cancellation on folder switch**: selecting a new folder while a
   previous batch is still analyzing just overwrites `self.threads`/
   `self.workers`; old threads keep running to completion in the background
   with no way to stop them, silently burning CPU/GPU.
7. **Dead signal**: `AIWorker.progress` is emitted but never connected to
   anything in `MainWindow` — the "Analysiere {file}" status is computed and
   thrown away.
8. **Unhandled crash on malformed PDFs**: `show_current_pdf()` calls
   `PdfReader.render_first_page()` with no try/except. A 0-page or corrupt PDF
   makes `doc.load_page(0)` raise, crashing the GUI thread (this one runs on
   the main thread, so it's a hard crash, not just a background worker
   failure).
9. **Unconstrained category field**: the LLM prompt describes categories in
   prose but doesn't enforce an enum, so `category` can come back as arbitrary
   free text — inconsistent filenames/categorization over time. (The stricter
   category enum logic actually lives in the dead `text_analyzer.py`, never
   used by the live `ai_analyzer.py` path.)
10. **6000-char truncation** of extracted text: for multi-page documents where
    key data (e.g. invoice totals, signatures, final amounts) lands on a later
    page, truncation silently drops it rather than prioritizing relevant
    sections.

## Recommended improvements, roughly prioritized

**Correctness / robustness (do first)**
- Delete `core/text_analyzer.py` and `core/ai_categorizer.py` references (or
  actually implement `AICategorizer` if the enum-based category classification
  was intentional) — don't leave an import that fails the moment it's touched.
- Fix `requirements.txt`: remove `openai`, add `ollama==0.6.2` (pin to what's
  actually installed).
- Wrap `PdfReader.render_first_page` (and ideally `extract_text`) calls in
  `show_current_pdf` with try/except, show a "Preview not available" message
  on failure instead of crashing.
- Make AI failures visible: when `info.get("error")`, show it in
  `confidence_label` or a status bar instead of silently returning.
- Harden JSON parsing in `AIAnalyzer.analyze`: strip code fences, and fall
  back to extracting the first `{...}` block via regex before giving up.

**Resource management**
- Cap concurrent AI workers (e.g. a small `QThreadPool`/semaphore of 2-3
  concurrent requests, since a single local Ollama instance can't usefully
  serve more in parallel anyway) instead of one thread per PDF.
- On folder switch, cancel/ignore results from the previous batch (e.g. tag
  each batch with a generation counter, discard stale `finished` signals).
- Wire up `AIWorker.progress` to a real status indicator (e.g. "Analyzing
  12/48…") since the plumbing already exists.

**UX**
- Add a visible progress bar/counter for batch analysis instead of only
  updating on the currently-viewed PDF.
- Add a "skip/undo last rename" action — currently a wrong rename requires
  manually finding the file and renaming back.
- Let users configure the Ollama model name and host (currently hardcoded
  `"qwen3:8b"`) via a settings field or `.env`, so switching models doesn't
  require a code edit.
- Persist per-file edits/results across app restarts (e.g. a small sidecar
  JSON or SQLite cache keyed by file path+hash) so re-opening a folder doesn't
  force re-analysis of everything.

**Project hygiene**
- Add a `.gitignore` (`.venv/`, `__pycache__/`, `*.pyc`, `.DS_Store`) before
  initializing git — right now the `.venv` folder sits inside the project
  root and would get committed wholesale on a naive `git init && git add -A`.
- Remove or clearly relabel `app.py` as a smoke test (e.g. move to
  `scripts/smoke_test.py`) so it's not mistaken for an alternate entry point.
- Add at least minimal tests for the pure-logic pieces that don't need Qt or
  Ollama: `FileManager.find_pdfs`, `normalize_date`, `build_filename_from_gui`
  logic, and `AIAnalyzer`'s JSON-parsing fallback (with a mocked `chat()`).
- Consider `pyproject.toml` + PyInstaller/briefcase packaging if this is meant
  to be distributed as a standalone app rather than run via `python main.py`.

## Suggested next step

If you want, I can start with the highest-value, lowest-risk fixes first:
removing the dead/broken `text_analyzer.py` import chain, fixing
`requirements.txt`, and adding crash-proofing around PDF preview + AI error
surfacing. That's a small, self-contained batch of changes with no behavior
change to the working paths.
