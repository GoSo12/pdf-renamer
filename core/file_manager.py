from pathlib import Path


class FileManager:

    @staticmethod
    def find_pdfs(folder):
        folder = Path(folder)

        if not folder.is_dir():
            return []

        # Einzelner Durchlauf über alle Eintraege statt zweier rglob()-Aufrufe
        # ("*.pdf" + "*.PDF"): rglob() matcht case-sensitiv, auch auf
        # case-insensitiven Dateisystemen (z.B. macOS/APFS) - eine Datei mit
        # Endung .PDF (ueblich bei Scannern/Windows-Exporten) wuerde sonst
        # nicht gefunden. Der manuelle Suffix-Vergleich ist case-insensitiv
        # und vermeidet zugleich Duplikate durch ueberlappende Muster.
        pdfs = sorted(
            p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"
        )

        return pdfs