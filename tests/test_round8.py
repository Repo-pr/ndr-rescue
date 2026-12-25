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


@pytest.mark.parametrize("text", ["Not interested, stop.", "ok ok stop.", "no no, stop"])
def test_short_stops(text):
    assert read(text).get("stop"), text


@pytest.mark.parametrize("text", ["मुझे देरी नहीं चाहिए", "delay nahi chahiye", "தாமதம் வேண்டாம்", "baar baar call nahi chahiye"])
def test_dont_want_delays_is_not_a_return_in_hindi_and_tamil(text):
    assert not read(text).get("return"), text


def test_a_day_while_a_prepaid_switch_is_being_sent_is_kept(store, tms, fake):
    from app import agent
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    store.run("UPDATE conversations SET state='processing', plan=? WHERE id=?", ('{"action": "prepaid"}', c))
    reply = send(store, tms, c, "tomorrow evening")
    cv = conv(store, c)
    assert cv["state"] == "processing" and cv["plan"]["next"]["slot"] == "evening", reply
    store.run("INSERT INTO outbox(tenant, awb, action, payload, idem_key, status, response, created_at, updated_at)"
              " VALUES(?,?,?,?,?,?,?,?,?)", (cv["tenant"], "AWB0001", "prepaid", "{}", "k-test", "done",
                                             '{"payment_link": "https://pay.example/x"}', "2026-12-23T00:00:00+00:00",
                                             "2026-12-23T00:00:00+00:00"))
    agent.follow_up(store, {})
    cv = conv(store, c)
    assert cv["state"] == "confirm" and cv["plan"]["action"] == "reattempt" and cv["plan"]["slot"] == "evening"


def test_a_finished_write_is_reported_when_a_person_holds_the_chat(store, tms, fake):
    from app import agent
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    store.run("UPDATE conversations SET state='processing' WHERE id=?", (c,))
    send(store, tms, c, "Saturday")                       # goes to a person, with pending_tell
    cv = conv(store, c)
    store.run("INSERT INTO outbox(tenant, awb, action, payload, idem_key, status, response, created_at, updated_at)"
              " VALUES(?,?,?,?,?,?,?,?,?)", (cv["tenant"], "AWB0001", "reattempt", "{}", "k-test2", "done", "null",
                                             "2026-12-23T00:00:00+00:00", "2026-12-23T00:00:00+00:00"))
    before = store.rows("SELECT COUNT(*) n FROM messages WHERE conversation_id=? AND sender='agent'", (c,))[0]["n"]
    agent.follow_up(store, {})
    after = store.rows("SELECT COUNT(*) n FROM messages WHERE conversation_id=? AND sender='agent'", (c,))[0]["n"]
    assert after == before + 1 and conv(store, c)["state"] == "human"
