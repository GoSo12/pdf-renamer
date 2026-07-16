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

# Obergrenze fuer die laengere Seitenkante der gerenderten Vorschau in Pixeln.
# Ein fester Zoomfaktor unabhaengig von der PDF-Seitengroesse ist ein
# Speicher-DoS-Vektor: der PDF-Standard erlaubt Seiten bis 14400x14400pt, was
# bei 3x-Zoom zu einem ~5,3-GB-Rohpuffer fuehrt, synchron im GUI-Thread
# berechnet (getestet, siehe TODO.md). 4000px liegt komfortabel ueber allen
# gaengigen Papierformaten bei 3x-Zoom (Letter 792pt -> 2376px, A4 842pt ->
# 2526px, Legal 1008pt -> 3024px, A3 1191pt -> 3573px) - die deckelt also nur
# tatsaechlich pathologische Seitengroessen, nicht normale Scans, reduziert den
# Rohpuffer der 14400pt-Extremseite aber trotzdem um mehr als das 100-fache
# (43200px -> 4000px Kante).
MAX_PREVIEW_DIMENSION = 4000


class PdfReader:

    @staticmethod
    def render_first_page(pdf_path):
        with _FITZ_LOCK:
            doc = fitz.open(pdf_path)
            page = doc.load_page(0)

            longest_edge = max(page.rect.width, page.rect.height)
            zoom = min(3.0, MAX_PREVIEW_DIMENSION / longest_edge) if longest_edge > 0 else 3.0

            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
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
