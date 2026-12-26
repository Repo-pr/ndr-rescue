"""Rounds 50, 52 and 56: two wishes in one message, short answers to our own day and time questions, and what
comes after the customer has switched to paying online. Plus FF1 in the chat page."""
import pytest
from app import agent
from tests.test_round13_14 import begin, send


def en(reply):
    return " ".join(getattr(r, "en", str(r)) for r in reply)


def test_pay_online_and_a_day_keeps_both(store, tms, fake):
    fake.ndrs["AWB0001"]["cod_amount"] = 499
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    first = en(send(store, tms, c, "pay online and bring tomorrow evening"))
    assert "online" in first.lower() and "day you gave" in first
    after = en(send(store, tms, c, "yes"))
    assert "pay here" in after.lower() and "evening" in after.lower() and "YES" in after.upper(), after
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["payment_mode"] != "COD" and fake.bookings("AWB0001") == 1


@pytest.mark.parametrize("answer", ["25", "25th", "25 ko", "25/12"])
def test_a_bare_date_answers_which_day(store, tms, fake, answer):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "evening")
    reply = en(send(store, tms, c, answer))
    assert "25 Dec" in reply and "evening" in reply.lower(), (answer, reply)


@pytest.mark.parametrize("answer, slot", [("5 ke baad", "evening"), ("between 4 and 6", "afternoon"), ("first half", "morning"),
                                          ("second half", "afternoon"), ("3", "evening"), ("1", "morning")])
def test_short_answers_to_which_time(store, tms, fake, answer, slot):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow")
    reply = en(send(store, tms, c, answer))
    assert slot in reply.lower() and "YES" in reply.upper(), (answer, reply)


def test_two_oclock_is_not_choice_two(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow")
    assert "afternoon" in en(send(store, tms, c, "2 baje")).lower()


@pytest.mark.parametrize("lang, text", [("en", "another day"), ("hinglish", "koi aur din"), ("hi", "किसी और दिन"), ("ta", "வேற நாள்")])
def test_another_day_asks_which_day(store, tms, fake, lang, text):
    fake.ndrs["AWB0001"]["cod_amount"] = 499
    c, _ = begin(store, tms, fake, lang=lang, reason="COD_NOT_READY")
    reply = en(send(store, tms, c, text))
    assert "3 days" in reply and agent.load(store, c)["state"] == "open", reply


def paid_online(store, tms, fake, lang="en"):
    fake.ndrs["AWB0001"]["cod_amount"] = 499
    c, _ = begin(store, tms, fake, lang=lang, reason="COD_NOT_READY")
    send(store, tms, c, "I'll pay online")
    send(store, tms, c, {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}[lang])
    return c


def test_link_real_then_asks_for_the_day(store, tms, fake):
    c = paid_online(store, tms, fake)
    reply = en(send(store, tms, c, "is this link real?"))
    assert "from us" in reply and "3 days" in reply and "pay online, or" not in reply, reply


@pytest.mark.parametrize("lang, text", [("en", "send the link again"), ("hinglish", "link dobara bhejo"), ("hi", "लिंक फिर से भेजो")])
def test_send_the_link_again(store, tms, fake, lang, text):
    c = paid_online(store, tms, fake, lang)
    link = agent.load(store, c)["plan"]["link"]
    assert link in en(send(store, tms, c, text))


def test_pay_the_rider_too(store, tms, fake):
    c = paid_online(store, tms, fake)
    assert "nothing to pay at the door" in en(send(store, tms, c, "should i pay the rider too?"))


@pytest.mark.parametrize("lang, text", [("en", "i paid"), ("hinglish", "maine pay kar diya"), ("hi", "मैंने पेमेंट कर दिया"),
                                        ("ta", "பணம் கட்டிட்டேன்")])
def test_i_paid_keeps_the_rescue_going(store, tms, fake, lang, text):
    c = paid_online(store, tms, fake, lang)
    reply = en(send(store, tms, c, text))
    assert agent.load(store, c)["state"] == "open" and "3 days" in reply, reply


def test_i_paid_with_no_link_still_goes_to_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "i paid")
    assert agent.load(store, c)["state"] == "human"


def test_quick_buttons_are_not_rebuilt_when_unchanged():
    page = open("app/static/chat.html", encoding="utf-8").read()
    assert "if (key === quickKey) return;" in page and "if (padKey === keypadKey) return;" in page


@pytest.mark.parametrize("text, day, slot", [("26 ko subah", 3, "morning"), ("25 को शाम", 2, "evening")])
def test_a_date_with_ko_and_a_slot(text, day, slot):
    from datetime import datetime
    from app import understand
    from app.dates import IST
    got = understand.read(text, datetime(2026, 12, 23, 10, tzinfo=IST))
    assert got.get("day") == day and got.get("slot") == slot, got


def test_anytime_once_the_day_is_known_offers_the_first_slot(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow")
    assert "morning" in en(send(store, tms, c, "kabhi bhi")).lower() and agent.load(store, c)["state"] == "confirm"


def test_anytime_with_no_day_asks(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "anytime")
    assert agent.load(store, c)["state"] == "open"


# Round 57 (UU1 to UU3)
def test_pay_online_and_a_bare_date_keeps_the_date(store, tms, fake):
    fake.ndrs["AWB0001"]["cod_amount"] = 499
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    send(store, tms, c, "pay online and come 25 evening")
    after = en(send(store, tms, c, "yes"))
    assert "25 Dec" in after and "evening" in after.lower(), after


def test_a_bare_date_after_the_address_is_saved(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, "Flat 7, Lake Road, near Metro Mall, 560038")
    send(store, tms, c, "yes")
    send(store, tms, c, "evening")
    reply = en(send(store, tms, c, "26"))
    assert "26 Dec" in reply and "full address" not in reply, reply


def test_a_bare_date_changes_the_plan_waiting_for_yes(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    reply = en(send(store, tms, c, "25"))
    assert "25 Dec" in reply and "evening" in reply.lower(), reply
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["next_attempt"] == {"date": "2026-12-25", "slot": "evening"}


def test_flat_number_before_a_slot_is_not_a_date():
    from datetime import datetime
    from app import understand
    from app.dates import IST
    assert "day" not in understand.read("flat 25 evening", datetime(2026, 12, 23, 10, tzinfo=IST))


# Round 61 (XX1, XX2)
@pytest.mark.parametrize("text, booked", [("yes 25", None), ("ok 25", None), ("haan 25", None), ("25 yes", None),
                                          ("yes, 26", None), ("yes 24", "2026-12-24")])
def test_a_yes_with_another_number_is_not_a_plain_yes(store, tms, fake, text, booked):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, text)
    got = (fake.ships["AWB0001"].get("next_attempt") or {}).get("date")
    assert got == booked, (text, got)


def test_yes_25_moves_the_plan_and_reads_it_back(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    reply = en(send(store, tms, c, "yes 25"))
    assert "25 Dec" in reply and "YES" in reply.upper()
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["next_attempt"]["date"] == "2026-12-25"


@pytest.mark.parametrize("text", ["3", "12"])
def test_a_bare_number_outside_the_window_changes_nothing(store, tms, fake, text):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, text)
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["next_attempt"]["date"] == "2026-12-24", text


def test_yes_with_a_flat_number_keeps_the_plan(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    reply = en(send(store, tms, c, "yes flat 25"))
    assert "25 Dec" not in reply, reply
