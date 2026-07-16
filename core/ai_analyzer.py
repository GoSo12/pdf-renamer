import json
import re
from ollama import chat


class AIAnalyzer:

    @staticmethod
    def _extract_json(answer: str):

        cleaned = answer.strip()
        cleaned = re.sub(r"^```(?:json)?|```$", "", cleaned, flags=re.IGNORECASE).strip()

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # Manche Modelle packen zusätzlichen Text um das JSON herum,
        # obwohl der Prompt das explizit untersagt.
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)

        if not match:
            return None

        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

    @staticmethod
    def analyze(text: str):

        prompt = f"""
Du bist ein Experte für die Analyse deutschsprachiger Dokumente.

Der OCR-Text kann von Rechnungen, Briefen, Verträgen,
Steuerunterlagen, Kontoauszügen, Büchern,
Dividendengutschriften oder beliebigen anderen Dokumenten stammen.

Extrahiere NUR die folgenden Felder.

Antworte AUSSCHLIESSLICH mit gültigem JSON.

Verwende exakt dieses Format:

{{
    "sender": "",
    "document_type": "",
    "date": "",
    "title": "",
    "confidence": 0.0
}}

Keine Erklärungen.
Kein Markdown.
Keine ```json Blöcke.
Nur das JSON.

OCR-Text:

{text[:6000]}
"""

        response = chat(
            model="qwen3:8b",
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

        answer = response["message"]["content"]

        print("========== KI Antwort ==========")
        print(answer)
        print("================================")

        data = AIAnalyzer._extract_json(answer)

        if data is None:
            print("Fehler: KI hat kein gültiges JSON geliefert.")
            return {"error": "Die KI-Antwort enthielt kein gültiges JSON."}

        return data