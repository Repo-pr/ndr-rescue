"""One test per problem the reviewer found in step 2 (items 1 to 8)."""
import http.client
import json
import threading
from datetime import datetime

import pytest

from app import dates, outbox, tms as tms_module
from app.tms import TMSUnavailable, urllib_transport
from tests.conftest import make_client
from tests.fake_tms import FakeTMS

AM = {"date": "2026-12-24", "slot": "morning"}
ADDR = {"line1": "Flat 302, Shanti Apartments", "landmark": "SBI ATM", "city": "Mumbai"}


def rows(store):
    return store.rows("SELECT * FROM outbox ORDER BY id")


# ---------------------------------------------------------------- item 1
def test_1_cut_off_reply_counts_as_no_reply(monkeypatch):
    class CutOff:
        status, headers = 200, {}

        def read(self):
            raise http.client.IncompleteRead(b'{"awb": "DLV', 40)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(tms_module.urllib.request, "urlopen", lambda req, timeout: CutOff())
    status, headers, body = urllib_transport("GET", "https://tms.test/v1/shipments/A", {}, None, 5)
    assert (status, body) == (None, None)


# ---------------------------------------------------------------- item 2
def test_2_hindi_and_tamil_digits_become_an_ascii_pincode(fake, tms):
    assert tms.pincode("४०००२१")["serviceable"] is True          # Hindi digits
    assert tms.pincode("௪௦௦௦௨௧")["serviceable"] is True          # Tamil digits
    assert fake.calls[-1][2] == "/v1/pincodes/400021"
    assert tms.pincode("४००")["valid"] is False                   # too short: no call needed
    assert tms.pincode("٤٠٠٠٢١")["valid"] is False                # other scripts are refused


def test_2_urls_are_always_plain_ascii(fake, tms):
    tms.shipment("AWB ४/1")
    assert all(path.isascii() for _, _, path in fake.calls)
    assert fake.calls[-1][2] == "/v1/shipments/AWB%20%E0%A5%AA%2F1"


def test_2_address_with_a_hindi_pincode_is_saved_and_sent_in_ascii(store, tms, fake):
    out = outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "४०००२१"})
    assert out.result == "done"
    assert json.loads(rows(store)[0]["payload"])["pincode"] == "400021"
    assert fake.ships["AWB0001"]["address"]["pincode"] == "400021"


# ---------------------------------------------------------------- item 3
def test_3_one_try_waits_at_most_5_seconds(fake, tms):
    tms.shipment("AWB0001")
    assert max(fake.timeouts) <= 5


def test_3_write_gives_up_within_25_seconds_when_the_tms_hangs(store, clock):
    fake = FakeTMS(clock)
    tms = make_client(fake, clock)
    fake.hang = True
    start = clock.now()
    out = outbox.write(store, tms, "AWB0001", "reattempt", AM)
    assert out.result == "pending"                  # left for flush()
    assert clock.now() - start <= 25.5
    assert rows(store)[0]["status"] == "pending"


def test_3_write_gives_up_within_25_seconds_on_endless_429s(store, clock):
    fake = FakeTMS(clock)
    tms = make_client(fake, clock)
    tms.transport = lambda *a: (429, {"retry-after": "8"}, {"error": {"code": "RATE_LIMITED"}})
    start = clock.now()
    out = outbox.write(store, tms, "AWB0001", "reattempt", AM)
    assert out.result == "pending" and clock.now() - start <= 25.5


def test_3_no_sleep_after_the_last_try(clock):
    fake = FakeTMS(clock)
    tms = make_client(fake, clock, max_tries=3)
    fake.down = True
    naps = []
    tms.sleep = lambda s: (naps.append(s), clock.sleep(s))
    tms.shipment("AWB0001")
    assert len(fake.calls) == 3 and len(naps) == 2


# ---------------------------------------------------------------- item 4
def test_4_ndr_raises_when_down_and_returns_none_when_missing(fake, tms):
    assert tms.ndr("NO_SUCH_AWB") is None
    fake.down = True
    with pytest.raises(TMSUnavailable):
        tms.ndr("AWB0001")


# ---------------------------------------------------------------- item 5
def watch_lock(tms):
    """Wrap the transport so it records whether the decide lock was held."""
    seen = []
    real = tms.transport

    def spy(*args):
        seen.append(outbox._decide.locked())
        return real(*args)
    tms.transport = spy
    return seen


def test_5_pincode_check_runs_outside_the_lock(store, tms):
    seen = watch_lock(tms)
    outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "400021"})
    assert seen and not any(seen)


def test_5_resending_a_pending_row_runs_outside_the_lock(store, clock):
    fake = FakeTMS(clock)
    tms = make_client(fake, clock, max_tries=1)
    fake.down = True
    outbox.write(store, tms, "AWB0001", "reattempt", AM)       # stays pending
    fake.down = False
    seen = watch_lock(tms)
    assert outbox.write(store, tms, "AWB0001", "reattempt", AM).result == "done"
    assert seen and not any(seen)


# ---------------------------------------------------------------- item 6
def test_6_corrected_address_after_a_done_one_goes_with_a_new_key(store, tms, fake):
    first = outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "400012"})
    second = outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "400021"})
    assert (first.result, second.result) == ("done", "done")
    a, b = rows(store)
    assert a["idem_key"] != b["idem_key"]
    assert fake.ships["AWB0001"]["address"]["pincode"] == "400021"


def test_6_same_address_again_is_a_duplicate(store, tms, fake):
    outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "400012"})
    assert outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "400012"}).result == "duplicate"


def test_6_no_corrected_address_after_a_return(store, tms):
    outbox.write(store, tms, "AWB0001", "rto", {"reason": "refused"})
    assert outbox.write(store, tms, "AWB0001", "address", {**ADDR, "pincode": "400012"}).result == "conflict"


def test_6_database_allows_several_addresses_but_one_reattempt(store):
    insert = ("INSERT INTO outbox(tenant, awb, action, payload, idem_key, status, attempts,"
              " created_at, updated_at) VALUES('t','A',?,'{}',?, 'done', 1, 'x', 'x')")
    store.run(insert, ("address", "k1"))
    store.run(insert, ("address", "k2"))                       # allowed now
    store.run(insert, ("reattempt", "k3"))
    with pytest.raises(Exception):
        store.run(insert, ("reattempt", "k4"))                 # still one only


# ---------------------------------------------------------------- item 7
def test_7_a_late_failure_never_turns_done_back_to_pending(store, clock):
    fake = FakeTMS(clock)
    tms = make_client(fake, clock, max_tries=1)
    fake.down = True
    outbox.write(store, tms, "AWB0001", "reattempt", AM)
    stale = rows(store)[0]                                       # an old copy, still "pending"
    fake.down = False
    outbox.flush(store, tms)                                     # finishes it: done
    fake.down = True
    tms_late = make_client(fake, clock, max_tries=1)
    outbox._send(store, tms_late, stale)                         # a slow second sender fails late
    assert rows(store)[0]["status"] == "done"


# ---------------------------------------------------------------- item 8
EVENING = datetime(2026, 12, 23, 17, 30, tzinfo=dates.IST)
TODAY_PM = {"date": "2026-12-23", "slot": "afternoon"}


def test_8_flush_does_not_resend_a_passed_slot_and_asks_a_person(store, clock, monkeypatch):
    fake = FakeTMS(clock)
    tms = make_client(fake, clock, max_tries=1)
    fake.down = True
    outbox.write(store, tms, "AWB0001", "reattempt", TODAY_PM)  # 10 AM: allowed, but TMS is down
    fake.down = False
    monkeypatch.setattr(dates, "now_ist", lambda: EVENING)       # flush runs at 5:30 PM
    sent_before = fake.writes_sent()
    outbox.flush(store, tms)
    assert fake.writes_sent() == sent_before                     # not resent
    row = rows(store)[0]
    assert row["status"] == "needs_human" and row["error"] == "SLOT_PASSED_BEFORE_SEND"


def test_8_flush_marks_done_if_the_shipment_shows_it_was_booked(store, clock, monkeypatch):
    fake = FakeTMS(clock, lose_rate=1.0)
    tms = make_client(fake, clock, max_tries=1)
    real = fake.__call__
    tms.transport = lambda m, *a: (None, {}, None) if m == "GET" else real(m, *a)
    outbox.write(store, tms, "AWB0001", "reattempt", TODAY_PM)  # booked, reply lost, check failed
    assert rows(store)[0]["status"] == "pending"
    tms.transport = fake
    fake.lose_rate = 0.0
    monkeypatch.setattr(dates, "now_ist", lambda: EVENING)
    outbox.flush(store, tms)
    assert rows(store)[0]["status"] == "done" and fake.bookings("AWB0001") == 1
