"""Feature 2: a note for the rider. Fixed English lines only, never the customer's own words."""
import re

import pytest

from app import understand
from tests.conftest import FIXED_NOW
from tests.test_agent import begin, conv, say as send


def wishes(text):
    return understand.read(text, FIXED_NOW).get("wishes", [])


@pytest.mark.parametrize("text,code", [
    ("call before coming", "call_before"), ("please call me before you come", "call_before"),
    ("aane se pehle call karna", "call_before"), ("आने से पहले फोन करना", "call_before"),
    ("call when you reach", "call_on_arrival"), ("pahunch kar call karna", "call_on_arrival"),
    ("leave it with the security guard", "guard"), ("guard ko de dena", "guard"), ("गार्ड को दे देना", "guard"),
    ("give it to my neighbour", "neighbour"), ("padosi ko de dena", "neighbour"),
    ("don't ring the bell, baby is sleeping", "no_bell"), ("bell mat bajana", "no_bell"),
    ("the lift is broken", "lift"), ("lift kharab hai", "lift"), ("come to gate 2", "gate:2"),
    ("gate number 3 se aana", "gate:3"),
])
def test_wishes_are_found(text, code):
    assert code in wishes(text), (text, wishes(text))


@pytest.mark.parametrize("text", ["don't call, just deliver", "guard ko mat dena", "don't leave it with the guard",
                                  "gate 250 is closed", "my number is 98" + "12345670"])
def test_not_a_wish(text):
    w = wishes(text)
    assert not [x for x in w if x in ("call_before", "call_on_arrival", "guard") or x.startswith("gate")], (text, w)


def test_call_before_coming_is_a_wish_not_a_hand_off():
    found = understand.read("call me before coming", FIXED_NOW)
    assert "call_before" in found.get("wishes", []) and found.get("handoff") != "call_me"


def test_call_me_alone_still_goes_to_a_person():
    assert understand.read("call me", FIXED_NOW).get("handoff") == "call_me"


def test_the_wish_is_read_back_and_goes_to_the_rider_as_a_fixed_line(store, tms, fake):
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, "tomorrow evening, and tell the boy the lift is broken, call before coming")
    assert "lift" in reply[-1].lower() and "call" in reply[-1].lower(), reply
    send(store, tms, c, "yes")
    note = fake.ships["AWB0001"]["last_note"]
    assert "Please call the customer before coming." in note and "lift is not working" in note
    assert "boy" not in note.lower()                       # never the customer's own words
    assert not re.search(r"\d{5,}", note)


def test_a_wish_after_the_read_back_reads_it_back_again(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    reply = send(store, tms, c, "please call before coming")
    assert fake.writes_sent() == 0 and "call" in reply[-1].lower()
    send(store, tms, c, "yes")
    assert "call the customer before coming" in fake.ships["AWB0001"]["last_note"]


def test_a_wish_alone_is_kept_until_the_day_comes(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "leave it with the guard")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    assert "security guard" in fake.ships["AWB0001"]["last_note"]


def test_a_disputed_attempt_adds_call_on_arrival(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "nobody came yesterday")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    assert "nobody came last time" in fake.ships["AWB0001"]["last_note"]


def test_a_wish_after_the_booking_goes_to_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    send(store, tms, c, "call before coming please")
    assert conv(store, c)["state"] == "human"


def test_same_day_and_slot_with_a_new_note_is_not_a_conflict(store, tms, fake):
    from app import outbox
    first = outbox.write(store, tms, "AWB0001", "reattempt", {"date": "2026-12-24", "slot": "evening", "note": "a"})
    again = outbox.write(store, tms, "AWB0001", "reattempt", {"date": "2026-12-24", "slot": "evening", "note": "b"})
    assert first.result == "done" and again.result == "duplicate" and fake.bookings("AWB0001") == 1
