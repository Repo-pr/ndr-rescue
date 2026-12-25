"""Round 8 (26 Dec): last small batch on reading before the features."""
import pytest

from app import understand
from tests.conftest import FIXED_NOW
from tests.test_agent import begin, conv, say as send


def read(text):
    return understand.read(text, FIXED_NOW)


@pytest.mark.parametrize("text", ["enough!! stop.", "I said no. Stop", "ok fine. STOP!", "kitni baar bolu. stop"])
def test_stop_as_its_own_sentence_anywhere(text):
    assert read(text).get("stop"), text


def test_stop_sentence_with_a_plan_waiting_never_books(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "enough!! stop.")
    send(store, tms, c, "ok")
    assert fake.bookings("AWB0001") == 0 and fake.ships["AWB0001"].get("opted_out")


@pytest.mark.parametrize("text", ["I don't want any more delays", "if you come late again I will return it",
                                  "I don't want another failed attempt", "agar phir late aaye to wapas kar dunga"])
def test_not_a_return(text):
    assert not read(text).get("return"), text


@pytest.mark.parametrize("text", ["I don't want it", "I don't want this", "I don't want the parcel anymore",
                                  "don't want it, take it back", "I do not want"])
def test_still_a_return(text):
    assert read(text).get("return"), text


def test_a_new_day_while_a_booking_is_being_sent_goes_to_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    cv = conv(store, c)
    store.run("UPDATE conversations SET state='processing' WHERE id=?", (c,))
    reply = send(store, tms, c, "Saturday")
    assert conv(store, c)["state"] == "human", reply


@pytest.mark.parametrize("text", ["ஓகே", "சரிங்க"])
def test_more_tamil_yes(store, tms, fake, text):
    c, _ = begin(store, tms, fake, lang="ta")
    send(store, tms, c, "நாளை மாலை")
    send(store, tms, c, text)
    assert fake.bookings("AWB0001") == 1


def test_talk_to_your_manager_goes_to_a_person():
    assert read("I want to talk to your manager").get("handoff")


@pytest.mark.parametrize("text", ["ram mandir ke saamne, House 4 Gandhi Road, 560038", "राम मंदिर के सामने, मकान 4, 560038",
                                  "பள்ளி எதிரில், Door 5 Gandhi Street, 560038"])
def test_landmark_opposite(text):
    a = read(text).get("address") or {}
    assert a.get("landmark"), (text, a)
