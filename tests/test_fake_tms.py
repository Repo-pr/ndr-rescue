"""The fake TMS must behave like the real sandbox did in the probe (docs/tms-probe.md)."""
from tests.fake_tms import FakeTMS

AM = {"date": "2026-12-24", "slot": "morning"}


def post(fake, awb, body, key, action="reattempt"):
    return fake("POST", f"https://tms.test/v1/shipments/{awb}/{action}",
                {"Authorization": f"Bearer {fake.key}", "Idempotency-Key": key}, body, 15)


def test_same_key_replays_without_booking_again(fake):
    post(fake, "AWB0001", AM, "k1")
    status, headers, _ = post(fake, "AWB0001", AM, "k1")
    assert status == 200 and headers.get("idempotent-replay") == "true"
    assert fake.bookings("AWB0001") == 1


def test_new_key_books_twice_like_the_real_one(fake):
    post(fake, "AWB0001", AM, "k1")
    post(fake, "AWB0001", AM, "k2")
    assert fake.bookings("AWB0001") == 2


def test_same_key_with_new_body_replays_the_old_answer(fake):
    post(fake, "AWB0001", AM, "k1")
    _, _, body = post(fake, "AWB0001", {"date": "2026-12-24", "slot": "evening"}, "k1")
    assert body["next_attempt"]["slot"] == "morning"


def test_a_422_is_not_saved_under_its_key(fake):
    # Probe answer (a): after a 422, the same key with a fixed body is applied.
    status, _, _ = post(fake, "AWB0001", {"date": "2026-12-24", "slot": "night"}, "k1")
    assert status == 422
    status, headers, _ = post(fake, "AWB0001", AM, "k1")
    assert status == 200 and "idempotent-replay" not in headers
    assert fake.bookings("AWB0001") == 1


def test_lost_reply_happens_after_the_write_is_applied(clock):
    fake = FakeTMS(clock, lose_rate=1.0)
    status, _, _ = post(fake, "AWB0001", AM, "k1")
    assert status is None and fake.bookings("AWB0001") == 1
