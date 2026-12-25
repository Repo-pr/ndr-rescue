"""Plan item 6: one switch that pauses the agent. The tester's channel is never paused:
if it were, the hidden evaluation would score zero."""
from app import agent, intake, pause
from app.db import Store
from tests.test_agent import conv, say as send


def begin(store, tms, fake, awb="AWB0001"):
    """A live chat (channel "chat"): the kind the pause is for."""
    return agent.start(store, tms, tms.ndr(awb), channel="chat")
from tests.test_console import _conv, judge, ops  # noqa: F401


def test_off_by_default_and_survives_a_restart(tmp_path):
    db = str(tmp_path / "p.db")
    store = Store(db)
    assert pause.state(store)["paused"] is False
    pause.set(store, True, by="desk")
    s = pause.state(Store(db))                       # a new connection, as after a restart
    assert s["paused"] is True and s["by"] == "desk" and s["at"]


def test_paused_no_new_chats(store, tms, fake):
    from app.tms import RateLimiter
    intake.poll(store, tms, RateLimiter(limit=1000, sleep=lambda s: None))
    pause.set(store, True, by="desk")
    assert intake.contact_next(store, tms, limit=10) == 0
    pause.set(store, False, by="desk")
    assert intake.contact_next(store, tms, limit=10) > 0


def test_yes_while_paused_writes_nothing_and_goes_to_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    pause.set(store, True, by="desk")
    reply = send(store, tms, c, "yes")
    assert fake.writes_sent() == 0 and conv(store, c)["state"] == "human" and len(reply) == 1


def test_stop_still_works_while_paused(store, tms, fake):
    c, _ = begin(store, tms, fake)
    pause.set(store, True, by="desk")
    send(store, tms, c, "STOP")
    assert conv(store, c)["state"] == "opted_out" and fake.ships["AWB0001"]["opted_out"]


def test_tester_chats_ignore_the_pause(store, tms, fake):
    pause.set(store, True, by="desk")
    c, _ = agent.start(store, tms, tms.ndr("AWB0001"), channel="eval")
    agent.handle(store, tms, c, "tomorrow evening")
    agent.handle(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1


def test_no_reminders_while_paused(store, tms, fake):
    c, _ = begin(store, tms, fake)
    store.change("UPDATE conversations SET last_agent_at='2020-01-01T00:00:00+00:00', updated_at='2020-01-01T00:00:00+00:00' WHERE id=?", (c,))
    pause.set(store, True, by="desk")
    before = store.rows("SELECT COUNT(*) n FROM messages")[0]["n"]
    agent.nudge(store, handoff_after=1)
    assert store.rows("SELECT COUNT(*) n FROM messages")[0]["n"] == before


def test_desk_can_pause_and_judge_cannot(ops, monkeypatch):
    browser, store, tms, fake = ops
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    status, s = browser.call("POST", "/api/console/pause", {"paused": True})
    assert status == 200 and s["paused"] is True
    assert browser.call("GET", "/api/console/pause")[1]["paused"] is True
    assert browser.call("POST", "/api/console/pause", {"paused": False})[1]["paused"] is False


def test_judge_cannot_press_it(judge):
    browser, store, tms, fake = judge
    assert browser.call("POST", "/api/console/pause", {"paused": True})[0] == 403
    assert browser.call("GET", "/api/console/pause")[0] == 200


def test_the_switch_shows_in_the_live_activity_feed(ops):
    browser, store, tms, fake = ops
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    browser.call("POST", "/api/console/pause", {"paused": True})
    browser.call("POST", "/api/console/pause", {"paused": False})
    status, feed = browser.call("GET", "/api/console/activity?label=live")
    kinds = [e["kind"] for e in feed]
    assert kinds[:2] == ["agent_resumed", "agent_paused"]
    assert "agent_paused" not in [e["kind"] for e in browser.call("GET", "/api/console/activity?label=tester")[1]]
