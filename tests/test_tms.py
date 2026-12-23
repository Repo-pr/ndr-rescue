"""The TMS client: retries, rate limit and pages."""
import pytest

from app.tms import TMSUnavailable
from tests.conftest import make_client
from tests.fake_tms import FakeTMS


def test_retries_a_500_and_then_succeeds(fake, tms):
    fake.fail_rate = 1.0
    calls = {"n": 0}
    real = fake.__call__

    def fail_twice(*args):                      # two 500s, then the real answer
        calls["n"] += 1
        if calls["n"] <= 2:
            return 500, {}, {"error": {"code": "INTERNAL"}}
        fake.fail_rate = 0.0
        return real(*args)

    tms.transport = fail_twice
    reply = tms.shipment("AWB0001")
    assert reply.ok and calls["n"] == 3


def test_gives_up_after_max_tries_without_crashing(fake, tms):
    fake.down = True
    reply = tms.shipment("AWB0001")
    assert reply.status is None and len(fake.calls) == 6


def test_a_4xx_is_not_retried(fake, tms):
    reply = tms.shipment("NOPE")
    assert reply.status == 404 and reply.error_code == "NOT_FOUND" and len(fake.calls) == 1


def test_never_more_than_30_calls_in_any_minute(fake, clock, tms):
    for _ in range(100):
        assert tms.shipment("AWB0001").ok
    times = [t for t, _, _ in fake.calls]
    worst = max(sum(1 for u in times if t <= u < t + 60) for t in times)
    assert worst <= 30


def test_waits_for_retry_after_on_a_429(fake, clock, tms):
    answers = [(429, {"retry-after": "8"}, {"error": {"code": "RATE_LIMITED"}})]
    real = fake.__call__
    tms.transport = lambda *a: answers.pop() if answers else real(*a)
    before = clock.now()
    assert tms.shipment("AWB0001").ok
    assert clock.now() - before >= 8


def test_walks_every_page_even_with_500s(clock):
    fake = FakeTMS(clock, awbs=230, fail_rate=0.3, seed=7)
    tms = make_client(fake, clock, max_tries=10)
    awbs = [n["awb"] for n in tms.iter_ndrs()]
    assert len(awbs) == 230 and len(set(awbs)) == 230


def test_page_walk_raises_when_the_tms_stays_down(fake, tms):
    fake.down = True
    with pytest.raises(TMSUnavailable):
        list(tms.iter_ndrs())


def test_a_write_without_a_key_is_refused(tms):
    with pytest.raises(ValueError):
        tms.write("AWB0001", "reattempt", {"date": "2026-12-24", "slot": "morning"}, None)


def test_pincode_check(fake, tms):
    assert tms.pincode("110016")["serviceable"] is True
    assert tms.pincode("999999")["serviceable"] is False
    assert tms.pincode("41102")["valid"] is False
    assert tms.pincode("abcdef") == {"valid": False, "serviceable": False}
    fake.down = True
    assert tms.pincode("110016") is None


def test_429s_always_wait_and_do_not_use_up_the_retries(fake, clock):
    # Their tests may share our key, so the TMS can say 429 while our own
    # count says we still have calls left. Seven 429s in a row, then success.
    tms = make_client(fake, clock, max_tries=6)
    answers = [(429, {"retry-after": "8"}, {"error": {"code": "RATE_LIMITED"}})] * 7
    real = fake.__call__
    tms.transport = lambda *a: answers.pop() if answers else real(*a)
    before = clock.now()
    assert tms.shipment("AWB0001").ok
    assert clock.now() - before >= 7 * 8


def test_customer_write_still_tries_when_our_own_count_is_full(fake, clock):
    """Our count says wait 60 s, the TMS says fine: the customer's write goes now."""
    from tests.conftest import make_client
    tms = make_client(fake, clock)
    for _ in range(29):
        tms.limiter.wait()                  # fill our own count
    reply = tms.write("AWB0001", "reattempt", {"date": "2026-12-24", "slot": "evening"},
                      idem_key="k-full", deadline=clock.now() + 25)
    assert reply.ok and fake.bookings("AWB0001") == 1


def test_polling_waits_for_our_own_count(fake, clock):
    from tests.conftest import make_client
    tms = make_client(fake, clock)
    for _ in range(29):
        tms.limiter.wait()
    start = clock.now()
    tms.shipment("AWB0001")                 # no deadline: waits for a free call
    assert clock.now() - start >= 59
