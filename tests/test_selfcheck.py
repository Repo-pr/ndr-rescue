"""The server self-checks (the parts that don't need the real TMS)."""
import pytest

from app import ai, config, selfcheck


def test_gemini_check_without_a_key_says_so(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(SystemExit) as e:
        selfcheck.gemini()
    assert "No GEMINI_API_KEY" in str(e.value)


def test_gemini_check_sends_masked_text_and_shows_the_answer(monkeypatch, capsys):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    sent = []
    monkeypatch.setattr(ai, "_gemini", lambda prompt: sent.append(prompt) or ("other_question", (180, 2)))
    selfcheck.gemini()
    out = capsys.readouterr().out
    assert "PASS" in out and "0123456789" not in out and "Ravi" not in sent[0]
    assert "##########" in sent[0]                       # the number reached Gemini as #s only
