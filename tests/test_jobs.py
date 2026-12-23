"""The every-minute job finishes pending writes for testers' saved keys too."""
from app import agent, jobs, outbox
from tests.conftest import make_client
from tests.fake_tms import FakeTMS


def test_flush_uses_the_testers_saved_key(store, clock):
    fake = FakeTMS(clock, key="tms_tester_key")
    tms = make_client(fake, clock, max_tries=1)
    c, _ = agent.start(store, tms, tms.ndr("AWB0001"))
    agent.handle(store, tms, c, "tomorrow evening")
    fake.down = True
    agent.handle(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 0
    fake.down = False
    assert jobs.keys_with_pending(store) >= {"tms_tester_key"}
    jobs.run_once(store, lambda key: make_client(fake, clock))   # what a restart does
    assert fake.bookings("AWB0001") == 1
    assert agent.load(store, c)["state"] == "done"
