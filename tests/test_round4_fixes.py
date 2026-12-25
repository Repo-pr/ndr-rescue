"""Fixes from the 25 Dec list, each with a failing test first."""
from datetime import datetime

import pytest

from app import dates
from app.templates import date_words, say
from tests.test_agent import begin, conv, say as send

FRI = datetime(2026, 12, 25, 10, 0, tzinfo=dates.IST)     # Sunday 27 is "day after tomorrow"
SAT = datetime(2026, 12, 26, 10, 0, tzinfo=dates.IST)     # Sunday 27 is "tomorrow"


def at(monkeypatch, when, fake=None):
    monkeypatch.setattr(dates, "now_ist", lambda: when)
    if fake is not None:
        fake.today = when.date()          # the fake TMS checks dates against its own "today"


def plan(store, c):
    return conv(store, c)["plan"] or {}


# ---------------------------------------------------------------- 1. a day-only Sunday
SUNDAY_WORDS = {
    FRI: [("en", "day after tomorrow"), ("hinglish", "parso"), ("hi", "परसों"), ("ta", "நாளை மறுநாள்"), ("en", "Sunday")],
    SAT: [("en", "tomorrow"), ("hinglish", "kal"), ("hi", "कल"), ("ta", "நாளை"), ("hinglish", "ravivar")],
}


@pytest.mark.parametrize("when,lang,text", [(w, l, t) for w, pairs in SUNDAY_WORDS.items() for l, t in pairs],
                         ids=lambda v: v.strftime("%a") if isinstance(v, datetime) else str(v))
def test_a_day_only_sunday_says_no_sundays_and_offers_the_nearest_days(store, tms, fake, monkeypatch, when, lang, text):
    at(monkeypatch, when, fake)
    c, _ = begin(store, tms, fake, lang=lang)
    reply = send(store, tms, c, text)[0]
    assert say("why_SUNDAY", lang) in reply                       # we don't deliver on Sundays
    assert "2026-12-27" not in str(plan(store, c)) and plan(store, c).get("date") is None
    assert date_words("2026-12-28", lang) in reply      # Monday is offered
    assert conv(store, c)["state"] == "open"
    send(store, tms, c, "yes")
    assert fake.writes_sent() == 0                                # nothing booked for a Sunday


def test_after_the_sunday_answer_the_customer_picks_an_offered_day(store, tms, fake, monkeypatch):
    at(monkeypatch, SAT, fake)
    c, _ = begin(store, tms, fake, lang="hinglish")
    send(store, tms, c, "kal")
    send(store, tms, c, "Mon 28 Dec")
    assert plan(store, c).get("date") == "2026-12-28" and plan(store, c).get("slot") is None
    send(store, tms, c, "shaam")
    send(store, tms, c, "haan")
    assert fake.bookings("AWB0001") == 1


# ---------------------------------------------------------------- 2. day buttons: allowed days, real dates
@pytest.mark.parametrize("when,expected", [
    (FRI, ["2026-12-25", "2026-12-26", "2026-12-28"]),       # Sunday 27 left out
    (SAT, ["2026-12-26", "2026-12-28", "2026-12-29"]),
    (datetime(2026, 12, 25, 18, 30, tzinfo=dates.IST), ["2026-12-26", "2026-12-28"]),   # today's slots all started
])
def test_day_buttons_only_offer_days_we_deliver(monkeypatch, when, expected):
    at(monkeypatch, when)
    assert dates.allowed_days() == expected


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
@pytest.mark.parametrize("when", [FRI, SAT], ids=["Fri", "Sat"])
def test_every_day_button_is_understood_as_its_date(monkeypatch, lang, when):
    from app.understand import date_for, read
    at(monkeypatch, when)
    for day in dates.allowed_days():
        label = date_words(day, lang)                       # what the button shows and sends
        assert date_for(read(label, when)["day"], when) == day, label


def test_tapping_a_day_button_after_the_sunday_answer_books_that_day(store, tms, fake, monkeypatch):
    at(monkeypatch, SAT, fake)
    c, _ = begin(store, tms, fake, lang="ta")
    send(store, tms, c, "நாளை")                             # Sunday: we offer other days
    send(store, tms, c, date_words("2026-12-28", "ta"))     # the Monday button
    send(store, tms, c, "மாலை")
    send(store, tms, c, "ஆம்")
    assert fake.bookings("AWB0001") == 1


# ---------------------------------------------------------------- 3. buttons whenever we ask for a day or slot
from app.routes.chat import _suggest  # noqa: E402
from app.understand import read  # noqa: E402


def suggest(store, c):
    return _suggest(store, conv(store, c))


def test_buttons_after_an_address_fix(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, "Flat 4, Rose Apts, near park, pincode 110016")
    send(store, tms, c, "yes")                         # address saved; the agent asks when to come
    assert suggest(store, c) == ["day", "slot"]


def test_buttons_after_a_prepaid_switch(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    send(store, tms, c, "online pay karunga")
    send(store, tms, c, "haan")                        # switched; the agent asks when to come
    assert suggest(store, c) == ["day", "slot"]


def test_after_the_sunday_answer_both_day_and_slot_buttons(store, tms, fake, monkeypatch):
    at(monkeypatch, SAT, fake)
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow")
    assert suggest(store, c) == ["day", "slot"]


@pytest.mark.parametrize("reason,first", [("COD_NOT_READY", "prepaid"), ("CUSTOMER_REFUSED", "return")])
def test_first_message_buttons_for_cash_not_ready_and_refused(store, tms, fake, reason, first):
    c, _ = begin(store, tms, fake, reason=reason)
    assert suggest(store, c) == [first, "day"]


PAY_WORDS = {"en": "Pay online", "hinglish": "Online pay karunga", "hi": "ऑनलाइन भुगतान करूँगा", "ta": "ஆன்லைனில் செலுத்துகிறேன்"}
RETURN_WORDS = {"en": "Return it", "hinglish": "Return kar do", "hi": "वापस भेज दो", "ta": "திருப்பி அனுப்புங்கள்"}


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_pay_and_return_buttons_are_understood_and_shown(lang):
    page = (__import__("pathlib").Path(__file__).resolve().parent.parent / "app/static/chat.html").read_text(encoding="utf-8")
    assert f'"{PAY_WORDS[lang]}"' in page and f'"{RETURN_WORDS[lang]}"' in page
    assert read(PAY_WORDS[lang], FRI).get("prepaid")
    assert read(RETURN_WORDS[lang], FRI).get("return")


def test_hinglish_pay_button_keeps_the_chat_in_hinglish(store, tms, fake):
    """Seen in the browser: "Online pay karunga" switched the chat to English."""
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY", lang="hinglish")
    send(store, tms, c, "Online pay karunga")
    assert conv(store, c)["lang"] == "hinglish"


# ---------------------------------------------------------------- 4. no payment link: never an empty "Pay here:"
@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_no_payment_link_means_no_empty_pay_here_and_a_person_follows_up(store, tms, fake, lang):
    fake.give_payment_link = False
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY", lang=lang)
    send(store, tms, c, "online pay")
    reply = " ".join(send(store, tms, c, "yes"))
    assert say("done_prepaid", lang, link="").split("{")[0][:12] not in reply or "http" not in reply
    assert ": ." not in reply and ":  ." not in reply and not reply.rstrip().endswith(":")
    assert say("prepaid_link_later", lang) in reply
    assert conv(store, c)["state"] == "human"                  # a person sends the link


def test_with_a_payment_link_the_customer_gets_it(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    send(store, tms, c, "online pay")
    reply = " ".join(send(store, tms, c, "yes"))
    assert "https://pay." in reply and conv(store, c)["state"] == "open"
