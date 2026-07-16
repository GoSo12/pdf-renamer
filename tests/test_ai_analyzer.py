import pytest

from core.ai_analyzer import AIAnalyzer


def test_extract_json_plain():
    assert AIAnalyzer._extract_json('{"sender": "A"}') == {"sender": "A"}


def test_extract_json_strips_code_fence():
    assert AIAnalyzer._extract_json('```json\n{"sender": "A"}\n```') == {"sender": "A"}


def test_extract_json_ignores_surrounding_text():
    answer = 'Hier ist das Ergebnis: {"sender": "A"} danke!'
    assert AIAnalyzer._extract_json(answer) == {"sender": "A"}


def test_extract_json_returns_none_when_no_json_present():
    assert AIAnalyzer._extract_json("kein json hier") is None


def test_extract_json_returns_none_on_malformed_json():
    assert AIAnalyzer._extract_json('{"broken": "json"') is None


def test_extract_json_handles_nested_objects():
    result = AIAnalyzer._extract_json('{"nested": {"a": 1}, "sender": "X"}')
    assert result == {"nested": {"a": 1}, "sender": "X"}


def test_analyze_returns_parsed_dict_on_valid_response(monkeypatch):
    def fake_chat(model, messages):
        return {
            "message": {
                "content": '{"sender": "Finanzamt München", "confidence": 0.94}'
            }
        }

    monkeypatch.setattr("core.ai_analyzer.chat", fake_chat)

    result = AIAnalyzer.analyze("Rechnungstext ...")

    assert result["sender"] == "Finanzamt München"
    assert result["confidence"] == 0.94


def test_analyze_returns_error_dict_on_unparsable_response(monkeypatch):
    def fake_chat(model, messages):
        return {"message": {"content": "Entschuldigung, ich kann kein JSON liefern."}}

    monkeypatch.setattr("core.ai_analyzer.chat", fake_chat)

    result = AIAnalyzer.analyze("Text")

    assert "error" in result


def test_analyze_propagates_connection_errors(monkeypatch):
    """AIAnalyzer.analyze() faengt selbst keine Verbindungsfehler ab - das macht
    erst der Aufrufer (AIWorker.run in gui/main_window.py). Dieser Test dokumentiert
    diesen Vertrag, damit er nicht versehentlich stillschweigend geaendert wird."""

    def fake_chat(model, messages):
        raise ConnectionError("Ollama nicht erreichbar")

    monkeypatch.setattr("core.ai_analyzer.chat", fake_chat)

    with pytest.raises(ConnectionError):
        AIAnalyzer.analyze("Text")


def test_analyze_truncates_prompt_to_6000_chars(monkeypatch):
    captured = {}

    def fake_chat(model, messages):
        captured["prompt"] = messages[0]["content"]
        return {"message": {"content": '{"sender": "X"}'}}

    monkeypatch.setattr("core.ai_analyzer.chat", fake_chat)

    long_text = "A" * 10_000
    AIAnalyzer.analyze(long_text)

    # Nur die ersten 6000 Zeichen des Originaltexts duerfen im Prompt auftauchen -
    # der Rest wird stillschweigend abgeschnitten (siehe TODO.md).
    assert "A" * 6000 in captured["prompt"]
    assert "A" * 6001 not in captured["prompt"]
