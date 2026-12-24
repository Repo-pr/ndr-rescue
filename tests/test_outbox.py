"""Safe write-back: never book twice, whatever the TMS does."""
import json
import threading

from app import outbox
from tests.conftest import make_client
from tests.fake_tms import FakeTMS

TOMORROW_AM = {"date": "2026-12-24", "slot": "morning"}
TOMORROW_PM = {"date": "2026-12-24", "slot": "evening"}


def rows(store):
    return store.rows("SELECT * FROM outbox ORDER BY id")


def test_a_normal_reattempt_is_saved_then_sent(store, tms, fake):
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "done"
    assert fake.bookings("AWB0001") == 1
    [row] = rows(store)
    assert row["status"] == "done" and row["idem_key"].startswith("ndr-")


def test_lost_reply_is_retried_with_the_same_key(store, tms, fake):
    fake.lose_rate = 1.0                        # every write applies, reply lost
    calls = {"n": 0}
    real = fake.__call__

    def lose_first_only(*args):
        calls["n"] += 1
        if calls["n"] > 1:
            fake.lose_rate = 0.0
        return real(*args)

    tms.transport = lose_first_only
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "done"
    assert fake.writes_sent() == 2              # sent twice...
    assert fake.bookings("AWB0001") == 1        # ...booked once


def test_same_decision_twice_is_a_duplicate(store, tms, fake):
    outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    again = outbox.write(store, tms, "AWB0001", "reattempt", dict(reversed(TOMORROW_AM.items())))
    assert again.result == "duplicate"
    assert fake.writes_sent() == 1 and fake.bookings("AWB0001") == 1


def test_a_different_slot_after_booking_goes_to_a_person(store, tms, fake):
    outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    change = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_PM)
    assert change.result == "conflict"
    assert fake.writes_sent() == 1              # the TMS never heard about evening


def test_crash_after_save_is_finished_by_flush(store, clock, fake):
    tms = make_client(fake, clock, max_tries=2)
    fake.down = True                            # TMS unreachable: row stays pending
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "pending" and fake.bookings("AWB0001") == 0
    key = rows(store)[0]["idem_key"]

    fake.down = False                           # "restart": the TMS is back
    [done] = outbox.flush(store, tms)
    assert done.result == "done" and fake.bookings("AWB0001") == 1
    assert rows(store)[0]["idem_key"] == key    # the saved key was reused


def test_tms_applied_it_but_we_never_heard_does_not_book_twice(store, clock, fake):
    tms = make_client(fake, clock, max_tries=1)
    fake.lose_rate = 1.0                        # TMS books it, we never hear back
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "done" and out.code == "CONFIRMED_FROM_SHIPMENT"
    fake.lose_rate = 0.0
    outbox.flush(store, tms)                    # nothing pending, nothing resent
    assert fake.bookings("AWB0001") == 1 and fake.writes_sent() == 1


def test_return_then_reattempt_is_refused_locally(store, tms, fake):
    # The real TMS accepted this and reopened the shipment. We must not.
    outbox.write(store, tms, "AWB0001", "rto", {"reason": "customer says not ordered"})
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "conflict" and fake.bookings("AWB0001") == 0


def test_no_write_at_all_after_a_return_except_opt_out(store, tms, fake):
    outbox.write(store, tms, "AWB0001", "rto", {"reason": "refused"})
    addr = {"line1": "Flat 1", "landmark": "Park", "city": "Delhi", "pincode": "110016"}
    assert outbox.write(store, tms, "AWB0001", "address", addr).result == "conflict"
    assert outbox.write(store, tms, "AWB0001", "prepaid", {"mode": "prepaid"}).result == "conflict"
    assert fake.writes_sent() == 1
    # STOP must always work, even after a return.
    assert outbox.write(store, tms, "AWB0001", "opt_out", {}).result == "done"


def test_after_opt_out_nothing_else_is_written(store, tms, fake):
    outbox.write(store, tms, "AWB0001", "opt_out", {})
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "opted_out" and fake.writes_sent() == 1


def test_bad_dates_never_reach_the_tms(store, tms, fake):
    for payload, code in [({"date": "2026-12-27", "slot": "morning"}, ("SUNDAY", "OUT_OF_WINDOW")),
                          ({"date": "2026-12-23", "slot": "morning"}, ("SLOT_PASSED",)),
                          ({"date": "2026-12-24", "slot": "night"}, ("BAD_SLOT",))]:
        out = outbox.write(store, tms, "AWB0002", "reattempt", payload)
        assert out.result == "invalid" and out.code in code
    assert fake.writes_sent() == 0 and rows(store) == []


def test_address_pincode_is_checked_before_writing(store, tms, fake):
    addr = {"line1": "Flat 302", "landmark": "SBI ATM", "city": "Delhi"}
    assert outbox.write(store, tms, "AWB0003", "address", {**addr, "pincode": "11001"}).code == "BAD_PINCODE"
    assert outbox.write(store, tms, "AWB0003", "address", {**addr, "pincode": "999999"}).code == "NOT_SERVICEABLE"
    assert fake.writes_sent() == 0
    assert outbox.write(store, tms, "AWB0003", "address", {**addr, "pincode": "110016"}).result == "done"


def test_address_is_not_sent_while_the_pincode_cannot_be_checked(store, clock, fake):
    """Found on the real sandbox: two runs of 5xx on the pincode check sent the
    chat to a person. Now the address is saved, held, and sent only after a
    later check says the pincode is served."""
    tms = make_client(fake, clock, max_tries=1)
    fake.down = True
    out = outbox.write(store, tms, "AWB0003", "address",
                       {"line1": "Flat 1", "landmark": "Park", "city": "Delhi", "pincode": "110016"})
    assert (out.result, out.code) == ("pending", "PINCODE_UNCHECKED")
    assert fake.writes_sent() == 0                       # never sent unchecked
    outbox.flush(store, tms)                              # still down: still held
    assert fake.writes_sent() == 0 and rows(store)[0]["status"] == "pending"
    fake.down = False
    outbox.flush(store, tms)
    assert rows(store)[0]["status"] == "done" and fake.writes_sent() == 1
    outbox.flush(store, tms)
    assert fake.writes_sent() == 1                        # once only


def test_a_held_address_whose_pincode_turns_out_unserved_is_never_sent(store, clock, fake):
    tms = make_client(fake, clock, max_tries=1)
    fake.down = True
    outbox.write(store, tms, "AWB0003", "address",
                 {"line1": "Flat 1", "landmark": "Park", "city": "Delhi", "pincode": "999999"})
    fake.down = False
    outbox.flush(store, tms)
    assert rows(store)[0]["status"] == "rejected" and rows(store)[0]["error"] == "NOT_SERVICEABLE"
    assert fake.writes_sent() == 0


def test_a_tms_refusal_is_recorded_not_retried(store, tms, fake):
    fake.ships["AWB0004"]["opted_out"] = True    # opted out somewhere else
    out = outbox.write(store, tms, "AWB0004", "prepaid", {"mode": "prepaid"})
    assert out.result == "rejected" and out.code == "OPTED_OUT"
    assert fake.writes_sent() == 1


def test_two_messages_at_the_same_time_book_once(store, clock):
    fake = FakeTMS(clock, lose_rate=0.5, seed=3)
    tms = make_client(fake, clock)
    results = []
    threads = [threading.Thread(target=lambda p=p: results.append(
        outbox.write(store, tms, "AWB0005", "reattempt", p).result))
        for p in [TOMORROW_AM, TOMORROW_AM, TOMORROW_PM, TOMORROW_AM]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert fake.bookings("AWB0005") == 1
    assert "conflict" in results or results.count("done") + results.count("duplicate") == 4


def test_chaos_hundreds_of_writes_zero_double_bookings(store, clock):
    """300 shipments, each confirmed 3 times, with 10% 500s and 30% lost replies."""
    fake = FakeTMS(clock, awbs=300, fail_rate=0.1, lose_rate=0.3, seed=11)
    tms = make_client(fake, clock, max_tries=3)
    for awb in fake.ships:
        for _ in range(3):
            outbox.write(store, tms, awb, "reattempt", TOMORROW_AM)
    # 900 confirms in one burst is far more than 29 calls a minute, so most
    # writes stay pending (each write gives up after 25 s). The flush that runs
    # every minute finishes them, with their saved keys.
    minutes = 0
    while store.rows("SELECT 1 FROM outbox WHERE status='pending'") and minutes < 120:
        clock.sleep(60)
        outbox.flush(store, tms)
        minutes += 1
    assert all(fake.bookings(a) == 1 for a in fake.ships)
    statuses = {r["status"] for r in rows(store)}
    assert statuses == {"done"}
    lost = fake.writes_sent() - 300
    print(f"\nchaos: {fake.writes_sent()} write calls for 300 bookings "
          f"({lost} repeats after 500s or lost replies), finished by {minutes} flushes, "
          f"0 double bookings")


def test_no_phone_or_address_text_in_the_outbox_error_column(store, tms):
    outbox.write(store, tms, "AWB0003", "address",
                 {"line1": "Flat 1", "landmark": "Park", "city": "Delhi", "pincode": "110016"})
    row = rows(store)[0]
    assert row["error"] is None
    assert "Flat 1" not in json.dumps(row["response"] or "")


def shipment_reads(fake):
    return sum(1 for _, m, p in fake.calls if m == "GET" and p.startswith("/v1/shipments/"))


def test_shipment_is_not_read_when_a_retry_works(store, tms, fake):
    fake.lose_rate = 1.0
    real = fake.__call__
    calls = {"n": 0}

    def lose_first(*args):
        calls["n"] += 1
        fake.lose_rate = 1.0 if calls["n"] == 1 else 0.0
        return real(*args)

    tms.transport = lose_first
    assert outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM).result == "done"
    assert shipment_reads(fake) == 0            # the same-key retry was enough


def test_shipment_is_read_once_only_after_every_retry_fails(store, clock):
    # The first write books it and loses the reply; then writes stop getting
    # through (reads still work), so every same-key retry fails too.
    fake = FakeTMS(clock, lose_rate=1.0)
    tms = make_client(fake, clock, max_tries=3)
    real = fake.__call__
    posts = {"n": 0}

    def writes_down_after_first(method, *args):
        if method == "POST":
            posts["n"] += 1
            if posts["n"] > 1:
                fake.calls.append((clock.now(), "POST", "(no reply)"))
                return None, {}, None
        return real(method, *args)

    tms.transport = writes_down_after_first
    out = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert out.result == "done" and out.code == "CONFIRMED_FROM_SHIPMENT"
    assert fake.writes_sent() == 3 and shipment_reads(fake) == 1
    assert fake.bookings("AWB0001") == 1


def test_a_tms_422_then_a_corrected_decision_gets_a_new_key(store, clock):
    # Our rules allow Sat 26 Dec; this fake TMS thinks today is 22 Dec, so it says 422.
    from datetime import date
    fake = FakeTMS(clock, today=date(2026, 12, 22))
    tms = make_client(fake, clock)
    bad = outbox.write(store, tms, "AWB0001", "reattempt", {"date": "2026-12-26", "slot": "morning"})
    assert bad.result == "rejected" and bad.code == "BAD_DATE"
    good = outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    assert good.result == "done" and fake.bookings("AWB0001") == 1
    first, second = rows(store)
    assert first["idem_key"] != second["idem_key"]


def test_real_crash_between_save_and_send_recovers_with_the_saved_key(tmp_path, clock, monkeypatch):
    """The process dies right after saving the row, before anything is sent."""
    from app.db import Store
    fake = FakeTMS(clock)
    tms = make_client(fake, clock)
    path = str(tmp_path / "ndr.db")
    store = Store(path)

    def crash(*args):
        raise SystemExit("power cut")           # nothing reaches the TMS
    real_send = outbox._send
    monkeypatch.setattr(outbox, "_send", crash)
    try:
        outbox.write(store, tms, "AWB0001", "reattempt", TOMORROW_AM)
    except SystemExit:
        pass
    # Put back only _send. (monkeypatch.undo() also removed the fixed test
    # clock, so this test started failing once the real date passed 24 Dec.)
    monkeypatch.setattr(outbox, "_send", real_send)
    assert fake.writes_sent() == 0
    saved_key = Store(path).rows("SELECT idem_key FROM outbox")[0]["idem_key"]

    restarted = Store(path)                      # a fresh start reads the same file
    [out] = outbox.flush(restarted, tms)
    assert out.result == "done" and fake.bookings("AWB0001") == 1
    sent_key = [c for c in fake.seen_keys][0]
    assert sent_key == saved_key
