"""D3: live activity feed, and the longest wait in "Needs a person"."""
from datetime import datetime, timedelta, timezone

from app import agent
from tests.test_console import _conv, ops  # noqa: F401

LOGIN = {"password": "right-password"}


def test_feed_lists_recent_events_newest_first_without_personal_data(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", LOGIN)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow evening")
    agent.handle(store, tms, c, "yes")
    status, feed = browser.call("GET", "/api/console/activity?label=live")
    assert status == 200 and feed
    assert feed[0]["awb"] == "AWB0001" and feed[0]["kind"] == "write_sent"
    assert all(e["kind"] != "write_saved" for e in feed)                      # noise left out
    assert [e["at"] for e in feed] == sorted([e["at"] for e in feed], reverse=True)
    assert set(feed[0]) <= {"at", "awb", "kind", "action", "result", "conversation_id"}


def test_feed_follows_the_tab(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", LOGIN)
    assert browser.call("GET", "/api/console/activity?label=demo")[1] == []


def test_longest_wait_counts_from_when_the_chat_went_to_a_person(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", LOGIN)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "the parcel was damaged")                     # goes to a person
    assert agent.load(store, c)["state"] == "human"
    then = (datetime.now(timezone.utc) - timedelta(minutes=42)).isoformat()
    store.change("UPDATE conversations SET updated_at=? WHERE id=?", (then, c))
    status, m = browser.call("GET", "/api/console/metrics")
    assert 41 <= m["live"]["longest_wait_minutes"] <= 43
    assert m["demo"]["longest_wait_minutes"] is None
