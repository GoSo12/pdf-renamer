from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QPushButton,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QFileDialog,
    QLineEdit,
    QProgressBar,
    QSizePolicy,
    QFrame,
)
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt, QObject, Signal, Slot, QThread, QSize
from pathlib import Path
from collections import OrderedDict
from core.file_manager import FileManager
from core.pdf_reader import PdfReader
from core.ai_analyzer import AIAnalyzer
from datetime import datetime

import os
import time

# "Aktenschrank" - ruhige, macOS-nahe Optik: viel Weißraum, Haarlinien statt
# Kästen um jedes Feld, eine einzige Akzentfarbe für Fortschritt/Primäraktion.
AKTENSCHRANK_QSS = """
QWidget#central {
    background-color: #F5F5F2;
}
QLabel#breadcrumb {
    color: #8A8A80;
    font-size: 12px;
}
QLabel#statusLine {
    color: #1C1D1B;
    font-size: 13px;
    font-weight: 600;
}
QLabel#aiStatus {
    color: #7A7A70;
    font-size: 12px;
}
QFrame#hairline {
    background-color: rgba(28, 29, 27, 0.14);
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QLabel#previewCard {
    background-color: #FFFFFF;
    border: 1px solid rgba(28, 29, 27, 0.14);
    border-radius: 10px;
    color: #ABAB9F;
    font-size: 13px;
}
QProgressBar#progressLine {
    background-color: rgba(28, 29, 27, 0.10);
    border: none;
    border-radius: 1px;
}
QProgressBar#progressLine::chunk {
    background-color: #3B6EA5;
    border-radius: 1px;
}
QLabel#caption {
    color: #8A8A80;
    font-size: 10px;
    font-weight: 600;
}
QLineEdit#fieldInput {
    border: none;
    border-bottom: 1px solid rgba(28, 29, 27, 0.14);
    border-radius: 0px;
    padding: 4px 2px 8px 2px;
    background: transparent;
    font-size: 14px;
    color: #1C1D1B;
}
QLineEdit#fieldInput:focus {
    border-bottom: 2px solid #3B6EA5;
    padding-bottom: 7px;
}
QLineEdit#filenameBox {
    font-family: "SF Mono", Menlo, Consolas, monospace;
    font-size: 12px;
    background-color: rgba(28, 29, 27, 0.05);
    border: 1px solid rgba(28, 29, 27, 0.14);
    border-radius: 6px;
    padding: 9px 10px;
    color: #1C1D1B;
}
QLineEdit#filenameBox:focus {
    border: 1px solid #3B6EA5;
}
QLabel#confidenceValue {
    font-family: "SF Mono", Menlo, Consolas, monospace;
    font-size: 13px;
    color: #1C1D1B;
}
QPushButton#primaryButton {
    background-color: #3B6EA5;
    color: white;
    border: none;
    border-radius: 7px;
    padding: 11px 16px;
    font-weight: 600;
    font-size: 13px;
}
QPushButton#primaryButton:hover { background-color: #33608F; }
QPushButton#primaryButton:pressed { background-color: #2A4F76; }
QPushButton#primaryButton:disabled {
    background-color: rgba(28, 29, 27, 0.14);
    color: rgba(28, 29, 27, 0.4);
}
QPushButton#quietButton {
    background-color: transparent;
    color: #1C1D1B;
    border: 1px solid rgba(28, 29, 27, 0.14);
    border-radius: 7px;
    padding: 8px 12px;
    font-size: 12.5px;
}
QPushButton#quietButton:hover { background-color: rgba(28, 29, 27, 0.05); }
QPushButton#quietButton:pressed { background-color: rgba(28, 29, 27, 0.10); }
QPushButton#quietButton:disabled {
    color: rgba(28, 29, 27, 0.35);
    border-color: rgba(28, 29, 27, 0.08);
}
"""


def format_breadcrumb(folder) -> str:
    if not folder:
        return "Kein Ordner ausgewählt"

    parts = Path(folder).parts
    tail = parts[-3:] if len(parts) > 3 else parts
    prefix = "… ▸ " if len(parts) > 3 else ""

    return prefix + " ▸ ".join(tail)


def format_duration(seconds: float) -> str:
    seconds = max(0, round(seconds))
    minutes, secs = divmod(seconds, 60)

    if minutes == 0:
        return f"{secs}s"

    if secs == 0:
        return f"{minutes} Min"

    return f"{minutes} Min {secs}s"

class AIWorker(QObject):
    finished = Signal(object, dict)
    progress = Signal(str)

    def __init__(self, pdf_path):
        super().__init__()
        self.pdf_path = pdf_path

    @Slot()
    def run(self):
        try:
            self.progress.emit(f"Analysiere {self.pdf_path.name}")

            text = PdfReader.extract_text(self.pdf_path)
            info = AIAnalyzer.analyze(text)

            self.finished.emit(self.pdf_path, info or {})

        except Exception as e:
            self.finished.emit(self.pdf_path, {"error": str(e)})

def normalize_date(date_str: str) -> str:
    if not date_str:
        return "0000.00.00"

    formats = [
        "%d.%m.%Y",
        "%Y-%m-%d",
        "%Y.%m.%d",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y.%m.%d")
        except ValueError:
            pass

    return "0000.00.00"

class MainWindow(QMainWindow):

    # Begrenzt parallele Ollama-Requests: mehr bringt auf Apple-Silicon-
    # Unified-Memory keinen Durchsatzgewinn, da die Bandbreite der Flaschenhals ist.
    MAX_CONCURRENT_AI_WORKERS = 3

    # Deckelt den Vorschau-Cache (siehe _get_cached_pixmap), damit sehr grosse
    # Ordner nicht unbegrenzt Speicher fuer gerenderte Vorschaubilder binden.
    PREVIEW_CACHE_MAX_ENTRIES = 30

    def __init__(self):
        super().__init__()

        self.folder = None
        self.pdfs = []
        self.current_index = 0

        self.setWindowTitle("PDF Renamer")
        self.resize(1200, 720)
        self.setStyleSheet(AKTENSCHRANK_QSS)

        central_widget = QWidget()
        central_widget.setObjectName("central")
        self.setCentralWidget(central_widget)

        # Hauptlayout (links | rechts)
        main_layout = QHBoxLayout()
        main_layout.setContentsMargins(28, 24, 28, 24)
        main_layout.setSpacing(32)

        self.threads = []
        self.workers = []
        self.results = {}
        self._ai_batch_total = 0
        self._ai_batch_done = 0
        self._batch_generation = 0
        self._batch_start_time = None
        self._preview_cache = OrderedDict()

        # -------------------------
        # Linke Seite: Vorschau-Karte
        # -------------------------
        left_layout = QVBoxLayout()

        self.pdf_preview = QLabel("Keine PDF ausgewählt")
        self.pdf_preview.setObjectName("previewCard")
        self.pdf_preview.setAlignment(Qt.AlignCenter)
        self.pdf_preview.setWordWrap(True)
        # Ignored statt Preferred: lange Fehlertexte (z.B. ein voller Dateipfad
        # in "Failed to open file '...'") duerfen das Fenster nicht in die
        # Breite zwingen - das Label darf innerhalb des Layouts frei
        # schrumpfen/wachsen, ohne dass sein Inhalt die Fenstergroesse
        # bestimmt (gleiches Muster wie bei breadcrumb_label/status_label).
        self.pdf_preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.pdf_preview.setMinimumWidth(500)
        self.pdf_preview.setMinimumHeight(650)

        left_layout.addWidget(self.pdf_preview)

        # -------------------------
        # Rechte Seite
        # -------------------------
        right_layout = QVBoxLayout()
        right_layout.setSpacing(10)

        open_row = QHBoxLayout()
        open_row.setSpacing(8)

        self.open_pdf_button = QPushButton("PDFs öffnen")
        self.open_pdf_button.setObjectName("quietButton")
        self.open_pdf_button.clicked.connect(self.select_pdfs)
        open_row.addWidget(self.open_pdf_button)

        self.button = QPushButton("Ordner auswählen")
        self.button.setObjectName("quietButton")
        self.button.clicked.connect(self.select_folder)
        open_row.addWidget(self.button)

        right_layout.addLayout(open_row)
        right_layout.addSpacing(14)

        self.breadcrumb_label = QLabel(format_breadcrumb(None))
        self.breadcrumb_label.setObjectName("breadcrumb")
        self.breadcrumb_label.setWordWrap(True)
        self.breadcrumb_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right_layout.addWidget(self.breadcrumb_label)

        self.status_label = QLabel("Keine PDF ausgewählt")
        self.status_label.setObjectName("statusLine")
        self.status_label.setWordWrap(True)
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right_layout.addWidget(self.status_label)

        self.ai_status_label = QLabel("")
        self.ai_status_label.setObjectName("aiStatus")
        self.ai_status_label.setWordWrap(True)
        self.ai_status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right_layout.addWidget(self.ai_status_label)

        self.ai_progress_bar = QProgressBar()
        self.ai_progress_bar.setObjectName("progressLine")
        self.ai_progress_bar.setTextVisible(False)
        self.ai_progress_bar.setFixedHeight(3)
        self.ai_progress_bar.setVisible(False)
        right_layout.addWidget(self.ai_progress_bar)

        self.ai_eta_label = QLabel("")
        self.ai_eta_label.setObjectName("aiStatus")
        self.ai_eta_label.setWordWrap(True)
        self.ai_eta_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right_layout.addWidget(self.ai_eta_label)

        right_layout.addWidget(self._hairline())

        nav_row = QHBoxLayout()
        nav_row.setSpacing(8)

        self.prev_button = QPushButton("← Vorherige")
        self.prev_button.setObjectName("quietButton")
        self.next_button = QPushButton("Nächste →")
        self.next_button.setObjectName("quietButton")

        nav_row.addWidget(self.prev_button)
        nav_row.addWidget(self.next_button)
        right_layout.addLayout(nav_row)

        self.prev_button.clicked.connect(self.prev_pdf)
        self.next_button.clicked.connect(self.next_pdf)

        processed_caption = QLabel("BEARBEITETE")
        processed_caption.setObjectName("caption")
        right_layout.addWidget(processed_caption)

        processed_row = QHBoxLayout()
        processed_row.setSpacing(8)

        self.prev_processed_button = QPushButton("← Vorherige")
        self.prev_processed_button.setObjectName("quietButton")
        self.next_processed_button = QPushButton("Nächste →")
        self.next_processed_button.setObjectName("quietButton")

        processed_row.addWidget(self.prev_processed_button)
        processed_row.addWidget(self.next_processed_button)
        right_layout.addLayout(processed_row)

        self.prev_processed_button.clicked.connect(self.prev_processed_pdf)
        self.next_processed_button.clicked.connect(self.next_processed_pdf)

        right_layout.addStretch()

        right_layout.addWidget(self._hairline())

        self.sender_edit = QLineEdit()
        self.sender_edit.setObjectName("fieldInput")
        right_layout.addLayout(self._field_group("ABSENDER", self.sender_edit))

        #self.category_edit = QLineEdit()
        #self.category_edit.setPlaceholderText("Kategorie")
        #right_layout.addWidget(self.category_edit)

        self.document_type_edit = QLineEdit()
        self.document_type_edit.setObjectName("fieldInput")
        right_layout.addLayout(self._field_group("DOKUMENTTYP", self.document_type_edit))

        self.date_edit = QLineEdit()
        self.date_edit.setObjectName("fieldInput")
        right_layout.addLayout(self._field_group("DATUM", self.date_edit))

        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("fieldInput")
        right_layout.addLayout(self._field_group("TITEL", self.title_edit))

        self.confidence_label = QLabel("–")
        self.confidence_label.setObjectName("confidenceValue")
        right_layout.addLayout(self._field_group("CONFIDENCE", self.confidence_label))

        right_layout.addSpacing(4)

        self.filename_edit = QLineEdit()
        self.filename_edit.setObjectName("filenameBox")
        right_layout.addLayout(self._field_group("DATEINAME", self.filename_edit))

        self.rename_button = QPushButton("Umbenennen")
        self.rename_button.setObjectName("primaryButton")
        self.rename_button.clicked.connect(self.rename_current_pdf)
        right_layout.addWidget(self.rename_button)

        self.filename_edit.returnPressed.connect(self.rename_current_pdf)

        self.sender_edit.textChanged.connect(self.update_filename)
        #self.category_edit.textChanged.connect(self.update_filename)
        self.date_edit.textChanged.connect(self.update_filename)
        self.title_edit.textChanged.connect(self.update_filename)

        # Beide Seiten zusammensetzen
        main_layout.addLayout(left_layout, 3)
        main_layout.addLayout(right_layout, 2)

        central_widget.setLayout(main_layout)

    @staticmethod
    def _hairline():
        line = QFrame()
        line.setObjectName("hairline")
        line.setFrameShape(QFrame.HLine)
        return line

    @staticmethod
    def _field_group(caption_text, widget):
        group = QVBoxLayout()
        group.setSpacing(2)

        caption = QLabel(caption_text)
        caption.setObjectName("caption")
        group.addWidget(caption)
        group.addWidget(widget)

        return group

    def closeEvent(self, event):

        for thread in self.threads:
            if thread.isRunning():
                thread.quit()

                # run() blockiert synchron auf den Ollama-Request; quit()
                # allein wirkt erst danach. Kurze Gnadenfrist, danach hart
                # beenden, damit der Prozess nicht auf einen hängenden
                # Netzwerk-Call wartet.
                if not thread.wait(200):
                    thread.terminate()
                    thread.wait()

        super().closeEvent(event)

    def prev_pdf(self):

        if not self.pdfs:
            return

        if self.current_index > 0:
            self.current_index -= 1
            self.update_view()
    
    def next_pdf(self):

        if not self.pdfs:
            return

        if self.current_index < len(self.pdfs) - 1:
            self.current_index += 1
            self.update_view()

    def prev_processed_pdf(self):

        for i in range(self.current_index - 1, -1, -1):
            if self.pdfs[i] in self.results:
                self.current_index = i
                self.update_view()
                return

    def next_processed_pdf(self):

        for i in range(self.current_index + 1, len(self.pdfs)):
            if self.pdfs[i] in self.results:
                self.current_index = i
                self.update_view()
                return

    def update_view(self):
        self.update_info_panel()
        self.show_current_pdf()

        if not self.pdfs:
            # Leerer/nicht gefundener Ordner: kein current_pdf-Zugriff moeglich,
            # sonst IndexError (z.B. beim Oeffnen eines leeren oder inzwischen
            # geloeschten Ordners - siehe TODO.md Bug 9).
            return

        current_pdf = self.pdfs[self.current_index]
        info = self.results.get(current_pdf)

        if info:
            self.apply_ai_result(info)

    def select_folder(self):

        folder = QFileDialog.getExistingDirectory(
            self,
            "Ordner auswählen"
        )

        if not folder:
            return

        self.load_folder(folder)
        
    def load_folder(self, folder):

        self.folder = folder
        self.pdfs = FileManager.find_pdfs(folder)
        self.current_index = 0

        self.results = {}
        self.start_ai_batch()

        self.update_view()
        
    def update_info_panel(self):

        self.breadcrumb_label.setText(format_breadcrumb(self.folder))

        if self.pdfs:
            current_name = self.pdfs[self.current_index].name
            position_text = f"PDF {self.current_index + 1} von {len(self.pdfs)}"
            self.status_label.setText(f"{position_text} — {current_name}")
        elif self.folder and not Path(self.folder).is_dir():
            # Unterscheidet "Ordner existiert nicht (mehr)" von "Ordner ist
            # leer" - beides sah vorher gleich aus ("0 von 0").
            self.status_label.setText(f"Ordner nicht gefunden: {self.folder}")
        elif self.folder:
            self.status_label.setText("Keine PDFs in diesem Ordner gefunden.")
        else:
            self.status_label.setText("Keine PDF ausgewählt")

        if not self.pdfs:
            return

        current_pdf = self.pdfs[self.current_index]
        info = self.results.get(current_pdf)

        if not info:
            self.sender_edit.clear()
            #self.category_edit.clear()
            self.document_type_edit.clear()
            self.date_edit.clear()
            self.title_edit.clear()

            self.filename_edit.clear()
            self.confidence_label.setStyleSheet("")
            self.confidence_label.setText("Analysiere…")

            return

        self.sender_edit.blockSignals(True)
        #self.category_edit.blockSignals(True)
        self.date_edit.blockSignals(True)
        self.title_edit.blockSignals(True)

        self.sender_edit.setText(info.get("sender", ""))
        #self.category_edit.setText(info.get("category", ""))
        self.document_type_edit.setText(info.get("document_type", ""))
        self.date_edit.setText(normalize_date(info.get("date", "")))
        self.title_edit.setText(info.get("title", ""))

        self.sender_edit.blockSignals(False)
        #self.category_edit.blockSignals(False)
        self.date_edit.blockSignals(False)
        self.title_edit.blockSignals(False)

        self.update_filename()
        
    def _get_cached_pixmap(self, pdf_path):
        # Gecacht nach (Pfad, mtime): eine geaenderte Datei (andere mtime)
        # erzeugt automatisch einen neuen Cache-Eintrag statt eines veralteten
        # Treffers. Cache haelt QPixmaps (nicht die rohen PNG-Bytes), damit
        # wiederholtes Rendering derselben PDF beim Hin-und-Herblaettern
        # entfaellt (siehe TODO.md) - das teure fitz-Rendering laeuft nur
        # einmal pro Datei/Version.
        cache_key = (pdf_path, pdf_path.stat().st_mtime)

        cached = self._preview_cache.get(cache_key)
        if cached is not None:
            self._preview_cache.move_to_end(cache_key)
            return cached

        img_data = PdfReader.render_first_page(pdf_path)
        pixmap = QPixmap()
        pixmap.loadFromData(img_data)

        self._preview_cache[cache_key] = pixmap
        if len(self._preview_cache) > self.PREVIEW_CACHE_MAX_ENTRIES:
            self._preview_cache.popitem(last=False)

        return pixmap

    def show_current_pdf(self):

        if not self.pdfs:
            self.pdf_preview.setPixmap(QPixmap())
            self.pdf_preview.setText("Keine PDF gefunden.")
            return

        pdf_path = self.pdfs[self.current_index]

        try:
            pixmap = self._get_cached_pixmap(pdf_path)
        except Exception as e:
            self.pdf_preview.setPixmap(QPixmap())
            self.pdf_preview.setText(f"Vorschau nicht verfügbar:\n{pdf_path.name}\n\n{e}")
            return

        # Innenabstand von der Kartenkante, damit das Bild nicht bis in die
        # abgerundeten Ecken der Vorschau-Karte reicht (QSS-border-radius
        # clippt Pixmap-Inhalte in Qt nicht zuverlässig).
        available = self.pdf_preview.size() - QSize(40, 40)

        self.pdf_preview.setText("")
        self.pdf_preview.setPixmap(
            pixmap.scaled(
                available,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
        )

    def rename_current_pdf(self):

        if not self.pdfs:
            return

        pdf_path = self.pdfs[self.current_index]

        new_name = self.filename_edit.text().strip()

        if not new_name:
            return

        # .pdf sicherstellen
        if not new_name.endswith(".pdf"):
            new_name += ".pdf"

        folder = os.path.dirname(pdf_path)
        new_path = self.get_unique_path(folder, new_name)

        try:
            os.rename(pdf_path, new_path)
            print("Umbenannt zu:", os.path.basename(new_path))

            # Analyse der umbenannten Datei entfernen
            self.results.pop(pdf_path, None)

            # Datei aus der Liste entfernen
            self.pdfs.pop(self.current_index)

            # Falls wir am Ende der Liste sind
            if self.current_index >= len(self.pdfs):
                self.current_index = max(0, len(self.pdfs) - 1)

            # Jetzt erst GUI aktualisieren
            self.update_view()

        except Exception as e:
            print("Fehler beim Umbenennen:", e)
        
    def select_pdfs(self):

        pdfs, _ = QFileDialog.getOpenFileNames(
            self,
            "PDFs auswählen",
            "",
            "PDF (*.pdf)"
        )

        if not pdfs:
            return

        self.folder = os.path.dirname(pdfs[0])
        self.pdfs = [Path(pdf) for pdf in pdfs]
        self.current_index = 0

        self.results = {}
        self.start_ai_batch()

        self.update_view()

    def build_filename_from_gui(self):

        def clean(text):
            return text.strip().replace(" ", "_").replace("/", "")

        parts = []

        date = self.date_edit.text().strip()
        sender = self.sender_edit.text().strip()
        #category = self.category_edit.text().strip()
        title = self.title_edit.text().strip()

        # Datum optional – aber wenn vorhanden, immer zuerst
        if date:
            parts.append(clean(date))

        if sender:
            parts.append(clean(sender))

        #if category:
        #    parts.append(clean(category))

        if title:
            parts.append(clean(title))

        # Falls wirklich alles leer ist
        if not parts:
            return "Unbekannt.pdf"

        return "_".join(parts) + ".pdf"

    def update_filename(self):
        self.filename_edit.setText(self.build_filename_from_gui())
    
    def get_unique_path(self, folder, filename):

        # Path-Traversal-Schutz: nur der reine Dateiname wird verwendet.
        # Pfadanteile im String ("../geheim.pdf", ein absoluter Pfad, o.ae.)
        # werden verworfen, statt sie an os.path.join() weiterzureichen -
        # sonst koennte os.rename() ausserhalb von `folder` landen (getestet,
        # siehe TODO.md).
        filename = os.path.basename(filename)

        base_name, ext = os.path.splitext(filename)
        candidate = os.path.join(folder, filename)

        counter = 1

        while os.path.exists(candidate):
            candidate = os.path.join(folder, f"{base_name}_{counter}{ext}")
            counter += 1

        return candidate
    
    def start_ai_batch(self):

        # self.threads/self.workers werden hier bewusst NICHT zurueckgesetzt:
        # ein `self.threads = []` wuerfe in CPython sofort (Refcounting) die
        # letzte Python-Referenz auf noch laufende QThreads eines alten
        # Batches weg - Qt bricht dann hart mit "QThread: Destroyed while
        # thread is still running" ab. Threads/Worker entfernen sich stattdessen
        # in start_next() selbst aus der Liste, sobald sie wirklich fertig sind.

        # Jeder Batch (= ein Ordner-/Auswahlwechsel) bekommt eine eigene
        # Generation. Threads aus einem alten Batch koennen beim Wechsel
        # nicht abgebrochen werden (sie haengen bereits im Ollama-Request),
        # laufen also im Hintergrund weiter. on_ai_finished() verwirft
        # Ergebnisse, deren Generation nicht mehr die aktuelle ist, damit sie
        # weder den Fortschrittszaehler noch self.results des NEUEN Batches
        # verfaelschen.
        self._batch_generation += 1
        generation = self._batch_generation

        self._ai_batch_total = len(self.pdfs)
        self._ai_batch_done = 0
        self._batch_start_time = time.monotonic()

        self.ai_status_label.setText("")
        self.ai_eta_label.setText("")
        self.ai_progress_bar.setValue(0)
        self.ai_progress_bar.setRange(0, max(self._ai_batch_total, 1))
        self.ai_progress_bar.setVisible(self._ai_batch_total > 0)

        # Eigene, in sich geschlossene Warteschlange pro Batch: ein alter
        # Batch (z.B. nach Ordnerwechsel) arbeitet seine restlichen Slots ab,
        # ohne mit der Queue des neuen Batches zu interferieren.
        pending = list(self.pdfs)

        def start_next():
            if not pending:
                return

            pdf = pending.pop(0)

            thread = QThread()
            worker = AIWorker(pdf)

            worker.moveToThread(thread)

            thread.started.connect(worker.run)
            worker.progress.connect(self.ai_status_label.setText)
            worker.finished.connect(
                lambda pdf_path, info, gen=generation: self.on_ai_finished(pdf_path, info, gen)
            )
            worker.finished.connect(lambda *_: start_next())

            worker.finished.connect(thread.quit)
            worker.finished.connect(worker.deleteLater)
            thread.finished.connect(thread.deleteLater)

            def cleanup(t=thread, wk=worker):
                # Erst hier, wenn der Thread wirklich beendet ist, die
                # Python-Referenzen loesen - siehe Kommentar am Anfang von
                # start_ai_batch().
                if t in self.threads:
                    self.threads.remove(t)
                if wk in self.workers:
                    self.workers.remove(wk)

            thread.finished.connect(cleanup)

            self.workers.append(worker)
            self.threads.append(thread)

            thread.start()

        for _ in range(min(self.MAX_CONCURRENT_AI_WORKERS, len(pending))):
            start_next()

    def on_ai_finished(self, pdf_path, info, generation):

        if generation != self._batch_generation:
            # Verspaetetes Ergebnis aus einem Batch, der durch einen
            # zwischenzeitlichen Ordnerwechsel bereits ueberholt ist - siehe
            # Kommentar in start_ai_batch(). Nicht mehr relevant, verwerfen.
            return

        self.results[pdf_path] = info

        self._ai_batch_done += 1
        self.ai_progress_bar.setValue(self._ai_batch_done)

        remaining = self._ai_batch_total - self._ai_batch_done

        if remaining <= 0:
            self.ai_progress_bar.setVisible(False)
            self.ai_status_label.setText("Analyse abgeschlossen")
            self.ai_eta_label.setText("")
        elif self._batch_start_time is not None:
            # Durchschnittliche Wanduhrzeit pro fertiger Datei ueber den
            # gesamten bisherigen Batch - beruecksichtigt implizit die
            # Parallelitaet der MAX_CONCURRENT_AI_WORKERS Worker, ohne sie
            # separat herausrechnen zu muessen.
            elapsed = time.monotonic() - self._batch_start_time
            avg_per_doc = elapsed / self._ai_batch_done
            eta = format_duration(avg_per_doc * remaining)
            self.ai_eta_label.setText(
                f"{self._ai_batch_done} von {self._ai_batch_total} fertig · ~{eta} verbleibend"
            )

        if self.pdfs and pdf_path == self.pdfs[self.current_index]:
            self.apply_ai_result(info)
        
    def apply_ai_result(self, info):

        if not info:
            return

        if "error" in info:
            self.confidence_label.setStyleSheet("color: #B23B3B;")
            self.confidence_label.setText(f"Fehler bei der Analyse: {info['error']}")
            return

        self.sender_edit.blockSignals(True)
        #self.category_edit.blockSignals(True)
        self.document_type_edit.blockSignals(True)
        self.date_edit.blockSignals(True)
        self.title_edit.blockSignals(True)

        self.sender_edit.setText(info.get("sender", ""))
        #self.category_edit.setText(info.get("category", ""))
        self.document_type_edit.setText(info.get("document_type", ""))
        self.date_edit.setText(normalize_date(info.get("date", "")))
        self.title_edit.setText(info.get("title", ""))
        

        self.sender_edit.blockSignals(False)
        #self.category_edit.blockSignals(False)
        self.document_type_edit.blockSignals(False)
        self.date_edit.blockSignals(False)
        self.title_edit.blockSignals(False)
        
        self.confidence_label.setStyleSheet("")
        self.confidence_label.setText(f"{info.get('confidence', 0):.0%}")

        self.update_filename()