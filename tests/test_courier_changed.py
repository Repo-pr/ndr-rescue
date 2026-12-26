"""Round 41 EE3: if the courier system changed the parcel between the opening and the YES (delivered, returned,
or rebooked by the desk), our YES must not overwrite it. One read of the shipment just before the write."""
import pytest
from app import agent
from tests.test_round13_14 import begin, send


@pytest.mark.parametrize("status", ["DELIVERED", "RTO_CONFIRMED"])
def test_delivered_or_returned_since_the_opening_sends_nothing(store, tms, fake, status):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    fake.ships["AWB0001"]["status"] = status
    reply = send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 0
    assert agent.load(store, c)["state"] == "human"
    assert "haven't changed anything" in reply[0].en


def test_rebooked_by_the_desk_sends_nothing(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    fake.ships["AWB0001"].update(status="REATTEMPT_SCHEDULED", next_attempt={"date": "2026-12-25", "slot": "morning"})
    reply = send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 0 and "already has a new delivery" in reply[0].en


def test_our_own_booking_can_still_be_changed(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1
    assert agent.load(store, c)["state"] in ("done", "closed")


def test_a_failed_read_never_blocks_the_write(store, tms, fake, monkeypatch):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    monkeypatch.setattr(tms, "shipment", lambda *a, **k: (_ for _ in ()).throw(TimeoutError()))
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1


def test_a_return_after_a_delivery_is_held_too(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    send(store, tms, c, "return it")
    fake.ships["AWB0001"]["status"] = "DELIVERED"
    send(store, tms, c, "yes")
    assert [e["event"] for e in fake.ships["AWB0001"]["timeline"]] == ["DELIVERY_FAILED"]


def test_a_second_failure_with_an_old_booking_left_on_the_record_still_books(store, tms, fake):
    """Round 49 LL1: status back to NDR, next_attempt yesterday: the old date means nothing."""
    fake.ships["AWB0001"].update(status="NDR", next_attempt={"date": "2026-12-22", "slot": "evening"})
    fake.ships["AWB0001"]["timeline"].append({"event": "REATTEMPT_SCHEDULED"})
    before = fake.bookings("AWB0001")
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == before + 1


def test_a_desk_booking_that_already_passed_does_not_block(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    fake.ships["AWB0001"].update(status="REATTEMPT_SCHEDULED", next_attempt={"date": "2026-12-22", "slot": "morning"})
    send(store, tms, c, "yes")
    assert agent.load(store, c)["state"] != "human"


def test_out_for_delivery_is_held(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    fake.ships["AWB0001"]["status"] = "OUT_FOR_DELIVERY"
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 0 and agent.load(store, c)["state"] == "human"
