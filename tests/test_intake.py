"""Intake: one conversation per NDR, however often we see it."""
import threading

from app import intake, timeline
from app.tms import RateLimiter
from tests.conftest import make_client
from tests.fake_tms import FakeTMS


def _limiter(clock, limit=1000):
    return RateLimiter(limit=limit, clock=clock.now, sleep=clock.sleep)


def test_poll_records_every_open_ndr_once(store, clock):
    fake = FakeTMS(clock, awbs=120)
    tms = make_client(fake, clock)
    assert intake.poll(store, tms, _limiter(clock)) == 120
    assert intake.poll(store, tms, _limiter(clock)) == 0          # second walk: nothing new
    assert store.rows("SELECT COUNT(*) n FROM ndrs")[0]["n"] == 120


def test_pages_shifting_mid_walk_skip_nothing(store, clock):
    """While we walk, NDRs close (drop out) and new ones arrive at the end."""
    fake = FakeTMS(clock, awbs=150)
    tms = make_client(fake, clock)
    real_get = fake._get
    calls = {"n": 0}

    def shifting_get(path):
        if "status=open&page" in path:
            calls["n"] += 1
            if calls["n"] == 2:                                   # after the first page read
                for a in ("AWB0003", "AWB0010", "AWB0077"):       # three close early in the list
                    fake.ships[a]["ndr"] = "closed"
                fake.add_ndr("AWB9001")                           # one new at the end
        return real_get(path)

    fake._get = shifting_get
    intake.poll(store, tms, _limiter(clock))
    seen = {r["awb"] for r in store.rows("SELECT awb FROM ndrs")}
    still_open = {a for a, s in fake.ships.items() if s["ndr"] == "open"} - {"AWB9001"}
    assert still_open <= seen                                     # nothing that stayed open was skipped
    intake.poll(store, tms, _limiter(clock))                      # the next walk finds the new one
    assert "AWB9001" in {r["awb"] for r in store.rows("SELECT awb FROM ndrs")}


def test_closed_ndrs_are_marked_closed(store, clock):
    fake = FakeTMS(clock, awbs=10)
    tms = make_client(fake, clock)
    intake.poll(store, tms, _limiter(clock))
    fake.ships["AWB0004"]["ndr"] = "closed"
    intake.poll(store, tms, _limiter(clock))
    row = store.rows("SELECT status FROM ndrs WHERE awb='AWB0004'")[0]
    assert row["status"] == "closed"


def test_webhook_and_poll_for_the_same_ndr_make_one_conversation(store, clock):
    fake = FakeTMS(clock, awbs=5)
    tms = make_client(fake, clock)
    assert intake.from_webhook(store, tms, {"event": "ndr.created", "data": {"awb": "AWB0002"}}) is True
    assert intake.from_webhook(store, tms, {"awb": "AWB0002"}) is False          # repeat
    intake.poll(store, tms, _limiter(clock))
    intake.contact_next(store, tms, limit=50)
    intake.contact_next(store, tms, limit=50)
    convs = store.rows("SELECT awb, COUNT(*) n FROM conversations GROUP BY awb")
    assert all(c["n"] == 1 for c in convs) and len(convs) == 5


def test_two_contact_runs_at_once_never_start_two_chats(store, clock):
    fake = FakeTMS(clock, awbs=30)
    tms = make_client(fake, clock)
    intake.poll(store, tms, _limiter(clock))
    threads = [threading.Thread(target=intake.contact_next, args=(store, tms, 30)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    convs = store.rows("SELECT awb, COUNT(*) n FROM conversations GROUP BY awb")
    assert len(convs) == 30 and all(c["n"] == 1 for c in convs)


def test_contact_order_is_most_rupees_first(store, clock):
    fake = FakeTMS(clock, awbs=3)
    fake.ndrs["AWB0001"]["cod_amount"] = 2500
    fake.ndrs["AWB0002"]["cod_amount"] = 99
    tms = make_client(fake, clock)
    intake.poll(store, tms, _limiter(clock))
    intake.contact_next(store, tms, limit=1)
    assert store.rows("SELECT awb FROM conversations")[0]["awb"] == "AWB0001"


def test_fake_or_unknown_webhook_starts_nothing(store, clock):
    fake = FakeTMS(clock, awbs=2)
    tms = make_client(fake, clock)
    assert intake.from_webhook(store, tms, {"awb": "NOT-REAL"}) is None
    assert intake.from_webhook(store, tms, {"hello": 1}) is None
    assert intake.from_webhook(store, tms, ["not", "a", "dict"]) is None


def test_polling_uses_at_most_half_the_rate_limit(store, clock):
    fake = FakeTMS(clock, awbs=50 * 40)                   # 40 pages, like the real feed
    tms = make_client(fake, clock)
    start = clock.now()
    intake.poll(store, tms, RateLimiter(limit=15, clock=clock.now, sleep=clock.sleep))
    gets = [t for t, m, p in fake.calls if "status=open&page" in p]
    assert len(gets) == 41                                # page 1 for the count, then 40 back to 1
    per_minute = max(sum(1 for t in gets if s <= t < s + 60) for s in gets)
    assert per_minute <= 15
    assert clock.now() - start >= 120                     # 40 pages at 15 a minute: over 2 minutes


def test_timeline_shows_found_saved_sent_and_messages(store, clock):
    from app import agent
    fake = FakeTMS(clock, awbs=2)
    tms = make_client(fake, clock)
    intake.from_webhook(store, tms, {"awb": "AWB0001"})
    intake.contact_next(store, tms)
    conv = store.rows("SELECT id FROM conversations")[0]["id"]
    agent.handle(store, tms, conv, "tomorrow evening")
    agent.handle(store, tms, conv, "yes")
    kinds = [i["kind"] for i in timeline.show(store, tms.tenant, "AWB0001")]
    for k in ("ndr_found", "contacted", "message_agent", "message_customer", "write_saved", "write_sent"):
        assert k in kinds
    assert kinds.index("write_saved") < kinds.index("write_sent")
    sent = [i for i in timeline.show(store, tms.tenant, "AWB0001") if i["kind"] == "write_sent"][0]
    assert sent["tries"] and sent["result"] == "done"
    why = [i["why"] for i in timeline.show(store, tms.tenant, "AWB0001") if i["kind"] == "message_agent"]
    assert any("confirm" in (w or "") for w in why)                 # the rule that fired is shown
