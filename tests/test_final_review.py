"""Last review before submitting: replies the rules misread, each found by a new hard chat."""
from datetime import datetime

import pytest

from app import dates
from app.understand import read

NOW = datetime(2026, 12, 22, 8, 0, tzinfo=dates.IST)          # a Tuesday


@pytest.mark.parametrize("text, day, slot", [
    ("Thursday after lunch pls", 2, "afternoon"),
    ("tomorrow before lunch", 1, "morning"),
    ("कल सुबह नहीं शाम को", 1, "evening"),                         # "not morning, evening" in Hindi letters
    ("நாளை காலை வேண்டாம் மாலை", 1, "evening"),
    ("I am in Delhi till Thursday, send Friday morning", 3, "morning"),
    ("Thursday tak bahar hu, Friday subah", 3, "morning"),
    ("kal tak bhej do shaam ko", 1, "evening"),                    # only one day named: that is the day
    ("exam hai kal, uske agle din shaam", 2, "evening"),           # was booked for the exam day
    ("kal ke agle din subah", 2, "morning"),
    ("my office is closed tomorrow. send to office thursday morning", 2, "morning"),
    ("office kal band hai, parso shaam", 2, "evening"),
])
def test_days_and_slots(text, day, slot):
    found = read(text, NOW)
    assert (found.get("day"), found.get("slot")) == (day, slot)


@pytest.mark.parametrize("text", [
    "same address, just call before coming", "Address is correct only", "address sahi hai", "पता सही है",
])
def test_the_address_is_right(text):
    assert read(text, NOW).get("address_ok")


@pytest.mark.parametrize("text", ["address sahi nahi hai", "is the address correct?", "my address is not correct"])
def test_the_address_is_not_right(text):
    assert not read(text, NOW).get("address_ok")


def test_same_address_words_are_never_saved():
    found = read("Its the same address only, flat 4b sunrise towers, link road, near SBI, 400064", NOW)
    assert found["address"]["line1"] == "flat 4b sunrise towers, link road"


@pytest.mark.parametrize("text", ["courier aaya nahi", "delivery boy aaya hi nahi", "पता सही है, कूरियर आया ही नहीं"])
def test_courier_never_came(text):
    assert read(text, NOW).get("dispute")


def test_stop_calling_asks_whether_to_stop():
    found = read("stop calling me again and again", NOW)
    assert found.get("stop_unsure") and not found.get("stop")


def test_what_is_in_it_in_hinglish():
    assert read("isme kya hai", NOW).get("question") == "contents"


# ---------------------------------------------------------------- whole chats, through the agent
from app import agent, dates as _dates                                   # noqa: E402
from app.db import Store                                                 # noqa: E402
from tests.conftest import make_client                                   # noqa: E402
from tests.fake_tms import FakeClock, FakeTMS                            # noqa: E402


def chat(monkeypatch, reason, *texts, lang="en", now=NOW):
    monkeypatch.setattr(_dates, "now_ist", lambda: now)
    clock = FakeClock()
    fake = FakeTMS(clock, awbs=1)
    fake.today = now.date()
    tms, store = make_client(fake, clock), Store(":memory:")
    ndr = tms.ndr("AWB0000")
    ndr["reason_code"] = reason
    ndr["customer"]["preferred_language"] = lang
    conv_id, _ = agent.start(store, tms, ndr, channel="eval")
    replies = [agent.handle(store, tms, conv_id, t) for t in texts]
    return replies, agent.load(store, conv_id), store.rows("SELECT action, status FROM outbox ORDER BY id")


@pytest.mark.parametrize("text", ["hello", "hi??", "hello, kaun?", "hello bhai kaun", "kon hai", "hi hi", "Hello, which parcel?", "Good morning", "who is this?", "kaun", "kis parcel ki baat", "नमस्ते", "யார் இது"])
def test_a_greeting_says_who_we_are(monkeypatch, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", text)
    assert "Dellivery" in replies[0][0] and conv["state"] == "open" and not conv["unclear"] and not writes


@pytest.mark.parametrize("text", ["address galat hai", "my address has changed", "I want to change my address", "मेरा पता बदल गया है", "முகவரி தவறு"])
@pytest.mark.parametrize("reason", ["ADDRESS_ISSUE", "CUSTOMER_NOT_REACHABLE"])
def test_a_wrong_address_asks_for_the_new_one(monkeypatch, text, reason):
    _, conv, writes = chat(monkeypatch, reason, text)
    assert conv["plan"]["action"] == "address_draft" and not writes


def test_an_address_does_not_change_the_language(monkeypatch):
    replies, conv, _ = chat(monkeypatch, "ADDRESS_ISSUE", "address galat hai", "Flat 7B, Green Park Society, Baner Road")
    assert conv["lang"] == "hinglish"


@pytest.mark.parametrize("text", ["any time is fine", "cash ready hai ab", "don't return it! I want it", "tomorrow morning or thursday evening"])
def test_wants_the_parcel_asks_for_the_day(monkeypatch, text):
    replies, conv, writes = chat(monkeypatch, "COD_NOT_READY", text)
    assert "day" in replies[0][0].lower() or "din" in replies[0][0]
    assert conv["state"] == "open" and not writes


@pytest.mark.parametrize("text", ["return", "Return please", "vendaam"])
def test_one_word_returns_still_need_a_yes(monkeypatch, text):
    _, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", text)
    assert conv["state"] == "confirm" and conv["plan"]["action"] == "rto" and not writes


def test_vendaam_to_a_plan_is_a_no(monkeypatch):
    _, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "tomorrow evening", "vendaam")
    assert conv["state"] == "open" and not writes


@pytest.mark.parametrize("text", ["fuck off", "madarchod", "मादरचोद"])
def test_swearing_closes_politely(monkeypatch, text):
    _, conv, writes = chat(monkeypatch, "CUSTOMER_REFUSED", text)
    assert conv["state"] == "closed" and not writes


def test_a_price_ask_with_a_yes_never_books(monkeypatch):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "tomorrow evening", "ok but give discount")
    assert "discount" in replies[1][0] and conv["state"] == "confirm" and not writes


def test_no_cash_offers_to_pay_online(monkeypatch):
    _, conv, writes = chat(monkeypatch, "COD_NOT_READY", "cash nahi hai")
    assert conv["state"] == "confirm" and conv["plan"]["action"] == "prepaid" and not writes


def test_small_leftovers():
    assert read("Good evening, kal subah", NOW).get("slot") == "morning"
    assert read("I want to change the day", NOW).get("any_day")
    assert read("mera saala le lega", NOW).get("question") == "someone_else"
    found = read("change delivery address to Flat 4, Sai Plaza, MG Road, near HDFC Bank, 400001", NOW)
    assert found["address"]["line1"] == "Flat 4, Sai Plaza, MG Road"


def test_the_shipment_list_comes_before_the_scorecard():
    """The brief asks for the live list first, so nobody has to scroll past the numbers to reach it."""
    from pathlib import Path
    page = (Path(__file__).parent.parent / "app/static/console.html").read_text(encoding="utf-8")
    assert page.index('id="list"') < page.index('id="scorePanel"')


@pytest.mark.parametrize("text, key, value", [
    ("kal 7 baje ke baad aana", "slot", "evening"), ("tomorrow after 8", "slot", "evening"), ("kal subah 7 baje ke baad", "slot", "morning"),
    ("tomorrow after 7 am", "slot", "morning"), ("veetla illa naalaiku, budhan kaalaila vaanga", "day", 1),
    ("बंद करो ये मैसेज", "stop", True), ("exchange chahiye", "handoff", "exchange"), ("when will it come?", "question", "where"),
    ("kab aayega", "question", "where"), ("पार्सल में क्या है", "question", "contents"), ("सामान नकली लग रहा है, वापस करो", "return", True),
    ("कार्ड से दे सकते हैं?", "prepaid", True), ("थोड़ा कम करो पैसे", "money", True), ("लैंडमार्क गलत है", "address_wrong", True), ("thik h", "yes", True),
])
def test_everyday_replies(text, key, value):
    assert read(text, NOW).get(key) == value
