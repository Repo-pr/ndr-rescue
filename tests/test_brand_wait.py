"""D6: per brand, how long to wait before the one reminder. Default: today's value."""
from datetime import datetime, timedelta, timezone

from app import agent, brands, config
from app.dates import IST
from tests.test_agent import begin
from tests.test_console import ops  # noqa: F401


def reminders(store, c):
    return [m for m in store.rows("SELECT note FROM messages WHERE conversation_id=?", (c,))
            if (m["note"] or "").startswith("no reply: the one reminder")]


def quiet_for(store, c, minutes):
    then = (noon().astimezone(timezone.utc) - timedelta(minutes=minutes)).isoformat()      # quiet until our "now"
    store.change("UPDATE conversations SET last_agent_at=? WHERE id=?", (then, c))


def noon():
    return datetime.now(IST).replace(hour=12, minute=0)


def test_default_is_todays_value(store):
    assert brands.get(store, "Plum")["remind_after_min"] == config.REMIND_AFTER_MIN == 60


def test_a_brand_with_a_shorter_wait_is_reminded_sooner(store, tms, fake):
    c, _ = begin(store, tms, fake)
    brand = agent.load(store, c)["brand"]
    assert brands.save(store, brand, "friendly", brands.ACTIONS, brands.LANGUAGES, remind_after_min=20) is None
    quiet_for(store, c, 25)
    agent.nudge(store, now=noon())
    assert len(reminders(store, c)) == 1


def test_a_brand_with_a_longer_wait_is_not_reminded_yet(store, tms, fake):
    c, _ = begin(store, tms, fake)
    brand = agent.load(store, c)["brand"]
    brands.save(store, brand, "friendly", brands.ACTIONS, brands.LANGUAGES, remind_after_min=180)
    quiet_for(store, c, 90)                               # past today's 60, not past 180
    agent.nudge(store, now=noon())
    assert reminders(store, c) == []


def test_values_out_of_range_are_refused(store):
    for bad in (0, 5, 2000):
        assert brands.save(store, "Plum", "friendly", brands.ACTIONS, brands.LANGUAGES, remind_after_min=bad)


def test_console_saves_it_and_shows_the_default(ops):  # noqa: F811
    browser, store, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    body = {"tone": "friendly", "actions": brands.ACTIONS, "languages": brands.LANGUAGES, "remind_after_min": 30}
    assert browser.call("POST", "/api/console/brands/Plum", body)[0] == 200
    listed = browser.call("GET", "/api/console/brands")[1]
    assert {b["name"]: b for b in listed["brands"]}["Plum"]["remind_after_min"] == 30
    assert listed["default_remind_after_min"] == config.REMIND_AFTER_MIN


def test_an_old_database_gets_the_new_column(tmp_path):
    import sqlite3
    from app.db import Store
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE brands (name TEXT PRIMARY KEY, tone TEXT NOT NULL DEFAULT 'friendly',"
                 " actions TEXT NOT NULL DEFAULT '[]', languages TEXT NOT NULL DEFAULT '[]')")
    conn.execute("INSERT INTO brands(name, tone, actions, languages) VALUES('Plum','formal','[\"reattempt\"]','[\"en\"]')")
    conn.commit(); conn.close()
    store = Store(str(path))
    assert brands.get(store, "Plum")["remind_after_min"] == config.REMIND_AFTER_MIN
