"""Plan item 3: read every chat in English, answer in the customer's language.
Our replies keep their exact English (fixed templates); a customer's message keeps what the rules
understood, never a translation and never an address."""
import re

import pytest

from app import agent
from app.templates import READY, T, Said, date_words, english, ready_replies, say, slot_words
from tests.test_agent import begin, say as send
from tests.test_console import _conv, judge, ops  # noqa: F401  (fixtures)

LANGS = ("en", "hinglish", "hi", "ta")


def fields_for(text):
    return {k: "X" for k in re.findall(r"{(\w+)}", text)}


@pytest.mark.parametrize("key", sorted(T))
def test_every_template_has_an_english_twin_with_the_same_fields(key):
    en = T[key]["en"]
    for lang in LANGS:
        text = T[key].get(lang, en)
        assert set(re.findall(r"{(\w+)}", text)) == set(re.findall(r"{(\w+)}", en)), (key, lang)
        said = say(key, lang, **fields_for(en))
        assert said.en == en.format(**fields_for(en))


def test_dates_and_slots_inside_a_reply_come_out_in_english():
    s = say("confirm_reattempt", "ta", date=date_words("2026-12-24", "ta"), slot=slot_words("evening", "ta"))
    assert "வியாழன்" in s and "Thu 24 Dec, evening" in s.en


def test_adding_replies_keeps_both_languages():
    s = say("why_SUNDAY", "hi") + " " + say("offer_days", "hi", days="X")
    assert isinstance(s, Said) and "Sunday" in s.en and english("plain text") is None


@pytest.mark.parametrize("lang,first,yes", [("hi", "कल शाम", "हाँ"), ("ta", "நாளை மாலை", "ஆம்"),
                                            ("hinglish", "kal shaam ko", "haan")])
def test_messages_keep_english_and_understood(store, tms, fake, lang, first, yes):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, first)
    send(store, tms, c, yes)
    rows = store.rows("SELECT sender, text, text_en, understood FROM messages WHERE conversation_id=? ORDER BY id", (c,))
    agent_rows = [r for r in rows if r["sender"] == "agent"]
    assert all(r["text_en"] for r in agent_rows), agent_rows               # every reply has its exact English
    assert any("Reply YES" in r["text_en"] for r in agent_rows)
    cust = [r for r in rows if r["sender"] == "customer"]
    assert "evening" in cust[0]["understood"] and cust[1]["understood"] == "yes"


def test_english_messages_store_no_twin(store, tms, fake):
    c, _ = begin(store, tms, fake, lang="en")
    send(store, tms, c, "tomorrow evening")
    assert all(r["text_en"] is None for r in store.rows("SELECT text_en FROM messages WHERE sender='agent'"))


def test_understood_never_holds_an_address_or_phone(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE", lang="hi")
    send(store, tms, c, "फ्लैट 12, रोज़ अपार्टमेंट, सिटी मॉल के पास, 560038, मेरा नंबर 98" + "12345670")
    u = store.rows("SELECT understood FROM messages WHERE sender='customer'")[-1]["understood"]
    assert not re.search(r"\d{5,}", u) and "रोज़" not in u and "12" not in u


def test_not_understood_is_said(store, tms, fake):
    c, _ = begin(store, tms, fake, lang="hi")
    send(store, tms, c, "zzzz qqqq")
    assert store.rows("SELECT understood FROM messages WHERE sender='customer'")[-1]["understood"] == "Not understood"


@pytest.mark.parametrize("lang", LANGS)
def test_ready_replies_in_every_language_promise_nothing(lang):
    from app.routes.console import PROMISES
    replies = ready_replies(lang)
    assert 6 <= len(replies) <= 8
    for r in replies:
        for t in (r["text"], r["en"]):
            assert t and not any(re.search(p, t.lower()) for p in PROMISES), t


def test_console_shows_english_and_ready_replies_and_masks_them(ops):
    browser, store, tms, fake = ops
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    c = _conv(store, "AWB0001")
    store.change("UPDATE conversations SET lang='hi' WHERE id=?", (c,))
    agent.handle(store, tms, c, "फ्लैट 12, रोज़ अपार्टमेंट, सिटी मॉल के पास, 560038")
    assert browser.call("POST", f"/api/console/conversations/{c}/takeover")[0] == 200
    status, d = browser.call("GET", f"/api/console/conversations/{c}")
    assert status == 200 and len(d["ready"]) == 7 and d["ready"][0]["en"].startswith("Hello")
    assert any(m.get("understood") for m in d["messages"] if m["sender"] == "customer")
    joined = " ".join((m.get("text_en") or "") + " " + (m.get("text") or "") for m in d["messages"])
    assert "560038" not in joined                                          # masked until "Show"


def test_old_messages_without_english_are_fine(ops):
    browser, store, tms, fake = ops
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    c = _conv(store, "AWB0001")
    store.change("UPDATE messages SET text_en=NULL, understood=NULL WHERE conversation_id=?", (c,))
    assert browser.call("GET", f"/api/console/conversations/{c}")[0] == 200


def test_judge_sees_masked_english_too(judge):
    browser, store, tms, fake = judge
    c = _conv(store, "AWB0001")
    store.change("UPDATE conversations SET lang='hi' WHERE id=?", (c,))
    agent.handle(store, tms, c, "फ्लैट 12, रोज़ अपार्टमेंट, सिटी मॉल के पास, 560038")
    status, d = browser.call("GET", f"/api/console/conversations/{c}")
    assert status == 200 and "560038" not in str(d["messages"])



def test_menu_numbers_and_address_parts_say_what_was_understood(store, tms, fake):
    c, _ = begin(store, tms, fake, lang="hi")
    send(store, tms, c, "zzzz qqqq")
    send(store, tms, c, "2")
    send(store, tms, c, "flat 5")
    got = [r["understood"] for r in store.rows("SELECT understood FROM messages WHERE sender='customer' ORDER BY id")]
    assert got == ["Not understood", "chose 2: fix the address", "gave part of the address"]


def test_hindi_address_read_back_keeps_its_english_frame(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE", lang="hi")
    send(store, tms, c, "मकान 45, गांधी रोड, शिव मंदिर के पास, 560038")
    en = store.rows("SELECT text_en FROM messages WHERE sender='agent' ORDER BY id DESC LIMIT 1")[0]["text_en"]
    assert en and en.startswith("To confirm") and "गांधी रोड" in en


@pytest.mark.parametrize("lang", LANGS)
def test_ready_replies_never_say_booked_and_speak_as_we(lang):
    from app.templates import ready_replies
    for r in ready_replies(lang):
        assert "booked" not in r["en"].lower()
        assert not re.search(r"रहा हूँ|बताता हूँ|भेजता हूँ|raha hoon|batata hoon|bhejta hoon|^I ", r["text"] + " " + r["en"])


def test_a_plan_read_back_again_keeps_its_english(store, tms, fake):
    c, _ = begin(store, tms, fake, lang="hi")
    send(store, tms, c, "कल शाम")
    send(store, tms, c, "zzzz qqqq")                       # off topic: the plan is read back word for word
    rows = store.rows("SELECT text, text_en FROM messages WHERE sender='agent' ORDER BY id DESC LIMIT 2")
    assert all(r["text_en"] for r in rows), rows
