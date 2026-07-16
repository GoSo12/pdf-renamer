import threading

import fitz

# PyMuPDF/MuPDF ist nicht thread-sicher fuer gleichzeitige Zugriffe: der GUI-
# Hauptthread rendert hier die Vorschau, waehrend gleichzeitig bis zu
# MAX_CONCURRENT_AI_WORKERS Hintergrund-Threads (gui/main_window.py, AIWorker)
# Text aus PDFs extrahieren - beides ueber diese Klasse. Ohne Sperre fuehrt das
# reproduzierbar zu Speicherkorruption/Abstuerzen (SIGSEGV), sobald waehrend
# einer laufenden Batch-Analyse eine PDF-Vorschau gerendert wird (z.B. Blaettern
# waehrend die Analyse noch laeuft - ein ganz normaler Nutzungsfall).
_FITZ_LOCK = threading.Lock()


class PdfReader:

    @staticmethod
    def render_first_page(pdf_path):
        with _FITZ_LOCK:
            doc = fitz.open(pdf_path)
            page = doc.load_page(0)
            pix = page.get_pixmap(matrix=fitz.Matrix(3, 3))
            img_data = pix.tobytes("png")
            doc.close()
            return img_data

    @staticmethod
    def extract_text(pdf_path):
        with _FITZ_LOCK:
            doc = fitz.open(pdf_path)
            text = ""

            for page in doc:
                text += page.get_text()

            doc.close()
            return text
