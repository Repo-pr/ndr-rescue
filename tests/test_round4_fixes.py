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
