"""Part B of the 25 Dec list: the attempt check.

When a customer says nobody came, or that they never refused, we say sorry,
record that they dispute the attempt, and still help them rebook. A dispute,
or an attempt stamped between 10 PM and 7 AM IST, is flagged for a person to
check. A flag says "needs checking", never "fake" (the courier's clock may be
wrong), and it never blocks or changes a rescue."""
import pytest

from app import attempts
from app.templates import say
from tests.test_agent import begin, conv, say as send
from tests.test_console import _conv, ops  # noqa: F401  (the ops fixture)

DISPUTES = {
    "en": ["nobody came to my house", "I never refused the parcel", "I was at home all day, no one came"],
    "hinglish": ["koi nahi aaya ghar pe", "maine mana nahi kiya tha", "main ghar pe hi tha, koi aaya hi nahi"],
    "hi": ["कोई नहीं आया", "मैंने मना नहीं किया था", "मैं घर पर ही था"],
    "ta": ["யாரும் வரவில்லை", "நான் மறுக்கவில்லை", "நான் வீட்டில் தான் இருந்தேன்"],
}
CASES = [(lang, text) for lang, texts in DISPUTES.items() for text in texts]


def flags(store, awb="AWB0001"):
    return {r["why"] for r in store.rows("SELECT why FROM attempt_flags WHERE awb=?", (awb,))}


# ---------------------------------------------------------------- B1. sorry, record, still help
@pytest.mark.parametrize("lang,text", CASES)
def test_a_dispute_gets_sorry_is_recorded_and_we_still_ask_when(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    replies = send(store, tms, c, text)
    assert replies[0] == say("sorry_dispute", lang)
    assert replies[-1] == say("ask_when", lang)                  # still help them rebook
    assert flags(store) == {"disputed"}
    kinds = [e["kind"] for e in store.rows("SELECT kind FROM events WHERE awb='AWB0001'")]
    assert "attempt_disputed" in kinds
    assert conv(store, c)["state"] == "open" and fake.writes_sent() == 0


@pytest.mark.parametrize("reason", ["CUSTOMER_REFUSED", "COD_NOT_READY"])
def test_never_refused_is_not_read_as_a_return_or_prepaid(store, tms, fake, reason):
    c, _ = begin(store, tms, fake, reason=reason)
    send(store, tms, c, "I never refused the parcel")
    assert (conv(store, c)["plan"] or {}).get("action") not in ("rto", "prepaid")


def test_a_dispute_with_a_day_and_slot_goes_straight_on_to_the_booking(store, tms, fake):
    c, _ = begin(store, tms, fake)
    replies = send(store, tms, c, "nobody came! please come tomorrow evening")
    assert replies[0] == say("sorry_dispute", "en")
    assert conv(store, c)["state"] == "confirm"
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1                          # B4: the flag never blocks the rescue


def test_a_second_dispute_does_not_add_a_second_flag(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "nobody came")
    send(store, tms, c, "seriously, nobody came")
    assert store.rows("SELECT COUNT(*) n FROM attempt_flags")[0]["n"] == 1


def test_the_words_never_say_fake():
    for lang in ("en", "hinglish", "hi", "ta"):
        assert "fake" not in say("sorry_dispute", lang).lower()
    for words in attempts.WHY_WORDS.values():
        assert "fake" not in words.lower()


# ---------------------------------------------------------------- B2. night stamps
@pytest.mark.parametrize("stamp,night", [
    ("2026-12-13T16:30:00.000Z", True),     # 10:00 PM IST
    ("2026-12-13T21:00:00Z", True),         # 2:30 AM IST
    ("2026-12-14T01:29:00Z", True),         # 6:59 AM IST
    ("2026-12-14T01:30:00Z", False),        # 7:00 AM IST
    ("2026-12-13T16:29:00Z", False),        # 9:59 PM IST
    ("2026-12-13T10:57:03.180Z", False),    # 4:27 PM IST
    (None, False), ("not a time", False),
])
def test_night_stamp_is_10pm_to_7am_ist(stamp, night):
    assert attempts.night_stamp(stamp) is night


def test_a_night_stamped_ndr_is_a_quiet_timeline_line_not_a_flag(store, tms, fake):
    # Plan item 0: pilot attempt times are spread evenly over 24 hours, so a night stamp is no sign.
    from app import intake
    ndr = tms.ndr("AWB0001")
    ndr["attempted_at"] = "2026-12-13T20:00:00Z"                  # 1:30 AM IST
    intake.record(store, tms.tenant, ndr, "poll")
    intake.record(store, tms.tenant, ndr, "poll")                 # seen again: still one line
    assert flags(store) == set()
    assert store.rows("SELECT COUNT(*) n FROM events WHERE kind='attempt_stamped_at_night'")[0]["n"] == 1


def _old_night_row(store, tenant, awb):
    store.run("INSERT OR IGNORE INTO attempt_flags(tenant, awb, why, at) VALUES(?,?,?,?)",
              (tenant, awb, "night", "2026-12-24T00:00:00+00:00"))


def test_a_daytime_ndr_is_not_flagged(store, tms, fake):
    from app import intake
    ndr = tms.ndr("AWB0001")
    ndr["attempted_at"] = "2026-12-13T06:00:00Z"                  # 11:30 AM IST
    intake.record(store, tms.tenant, ndr, "poll")
    assert flags(store) == set()


def test_a_night_flag_never_stops_the_rescue(store, tms, fake):
    from app import intake
    ndr = tms.ndr("AWB0001")
    ndr["attempted_at"] = "2026-12-13T20:00:00Z"
    intake.record(store, tms.tenant, ndr, "poll")
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1


# ---------------------------------------------------------------- B3. console
def test_console_list_shows_flags_and_filters_by_them(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    attempts.flag(store, tms.tenant, "AWB0002", "disputed")
    _old_night_row(store, tms.tenant, "AWB0002")
    _old_night_row(store, tms.tenant, "AWB0003")                  # an old night row alone shows nothing
    status, rows = browser.call("GET", "/api/console/ndrs")
    by_awb = {r["awb"]: r for r in rows}
    assert by_awb["AWB0002"]["flags"] == ["disputed"] and by_awb["AWB0003"]["flags"] == []
    assert by_awb["AWB0001"]["flags"] == []
    status, rows = browser.call("GET", "/api/console/ndrs?flagged=1")
    assert [r["awb"] for r in rows] == ["AWB0002"]


def test_console_attempt_check_panel_counts_by_city_and_reason(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    attempts.flag(store, tms.tenant, "AWB0002", "disputed")
    attempts.flag(store, tms.tenant, "AWB0003", "disputed")
    _old_night_row(store, tms.tenant, "AWB0002")
    _old_night_row(store, tms.tenant, "AWB0004")                  # old night rows are never counted
    status, body = browser.call("GET", "/api/console/attempt-check")
    assert status == 200
    assert body["shipments"] == 2
    assert {r["why"]: r["n"] for r in body["by_why"]} == {"disputed": 2}
    assert sum(r["n"] for r in body["by_city"]) == 2               # counted once per shipment
    assert sum(r["n"] for r in body["by_reason"]) == 2
    assert all("fake" not in r["words"].lower() for r in body["by_why"])
    status, demo = browser.call("GET", "/api/console/attempt-check?label=demo")
    assert demo["shipments"] == 0                                   # the panel follows the tab: these are live


def test_conversation_detail_says_why_it_needs_checking(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    _old_night_row(store, tms.tenant, "AWB0001")
    attempts.flag(store, tms.tenant, "AWB0001", "disputed")
    status, body = browser.call("GET", f"/api/console/conversations/{_conv(store, 'AWB0001')}")
    assert body["checks"] == [attempts.WHY_WORDS["disputed"]]
