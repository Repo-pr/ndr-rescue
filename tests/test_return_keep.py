"""Round 67, BA3: a return waiting for YES is dropped when the customer says they want the parcel or wants to think."""
import pytest

from tests.test_final_review import chat

KEEP = {"en": ["yes I want it", "I will take it"], "hinglish": ["nahi main le lunga", "rakh lunga"],
        "hi": ["मैं ले लूँगा", "रख लूँगा"], "ta": ["நான் வாங்கிக்கிறேன்", "naan vaangikkiren"]}
THINK = {"en": ["wait", "can I think about it?"], "hinglish": ["ruko soch ke batata hoon"], "hi": ["सोच के बताता हूँ"],
         "ta": ["யோசித்து சொல்கிறேன்"]}


@pytest.mark.parametrize("lang,text", [(l, t) for l, ts in {**KEEP}.items() for t in ts])
def test_wanting_the_parcel_drops_the_return(monkeypatch, lang, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_REFUSED", "return it", text, "ok", "yes", lang=lang)
    assert "rto" not in [w["action"] for w in writes], (lang, text, replies)


@pytest.mark.parametrize("lang,text", [(l, t) for l, ts in THINK.items() for t in ts])
def test_wanting_to_think_drops_the_return(monkeypatch, lang, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_REFUSED", "return it", text, "ok", lang=lang)
    assert "rto" not in [w["action"] for w in writes], (lang, text, replies)


@pytest.mark.parametrize("text", ["yes", "yes return it", "haan return kar do", "yes cancel it"])
def test_a_real_yes_still_returns(monkeypatch, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_REFUSED", "return it", text)
    assert [w["action"] for w in writes] == ["rto"], (text, replies)


def test_wait_with_a_day_plans_that_day(monkeypatch):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_REFUSED", "return it", "no wait, deliver it tomorrow evening", "yes")
    assert [w["action"] for w in writes] == ["reattempt"], replies
