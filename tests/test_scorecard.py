"""Feature 1: pilot scorecard. Hand-computed rupees on a small fixed set, and the edge cases."""
from datetime import datetime, timedelta, timezone

import pytest

from app import scorecard, timeline
from tests.test_agent import begin, say as send
from tests.test_console import _conv, ops  # noqa: F401  (the ops fixture)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def _src(store, c, source="poll"):
    store.run("UPDATE ndrs SET source=?, conversation_id=? WHERE awb=(SELECT awb FROM conversations WHERE id=?)",
              (source, c, c))


def test_no_one_contacted_says_nothing_not_zero(store):
    s = scorecard.build(store, ["poll", "webhook"], NOW)
    assert s["contacted"] == 0 and s["cost"]["per_rescue_rupees"] is None
    assert all(g["value"] is None for g in s["goals"])


def test_contacted_but_no_rescue_has_no_cost_per_rescue(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "poll")
    c, _ = begin(store, tms, fake)
    _src(store, c)
    s = scorecard.build(store, ["poll"], NOW)
    assert s["contacted"] == 1 and s["rescued"] == 0
    assert s["cost"]["per_rescue_rupees"] is None and s["cost"]["parts"][0]["count"] >= 1


def test_cost_per_rescue_by_hand(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "poll")
    c, _ = begin(store, tms, fake)
    _src(store, c)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    # 3 agent messages (opening, read-back, booked); no AI; no desk time.
    s = scorecard.build(store, ["poll"], NOW)
    assert s["rescued"] == 1
    assert s["cost"]["parts"][0]["count"] == 3
    assert s["cost"]["per_rescue_rupees"] == round(3 * 0.115, 2)


def test_desk_minutes_from_takeover_to_handback_and_open_ones(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "poll")
    c, _ = begin(store, tms, fake)
    _src(store, c)
    t0 = NOW - timedelta(minutes=30)
    store.run("INSERT INTO events(tenant, awb, at, kind, detail) VALUES(?,?,?,?,?)", (tms.tenant, "AWB0001", t0.isoformat(), "takeover", "{}"))
    store.run("INSERT INTO events(tenant, awb, at, kind, detail) VALUES(?,?,?,?,?)", (tms.tenant, "AWB0001", (t0 + timedelta(minutes=6)).isoformat(), "handback", "{}"))
    store.run("INSERT INTO events(tenant, awb, at, kind, detail) VALUES(?,?,?,?,?)", (tms.tenant, "AWB0001", (NOW - timedelta(minutes=4)).isoformat(), "takeover", "{}"))
    s = scorecard.build(store, ["poll"], NOW)
    desk = s["cost"]["parts"][2]
    # The handback is the person's last action (6 min); the open stretch counts 4 min up to now: 10.
    assert desk["count"] == 10.0 and desk["rupees"] == round(10 * 250 / 60, 2)
    assert s["cost"]["desk_still_open"] == 1


def test_sample_and_tester_chats_are_never_counted_as_live(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "eval")
    c, _ = begin(store, tms, fake)
    _src(store, c, "eval")
    assert scorecard.build(store, ["poll", "webhook"], NOW)["contacted"] == 0
    assert scorecard.build(store, ["eval"], NOW)["contacted"] == 1


def test_returns_and_reattempt_success_say_not_measurable(store):
    goals = {g["name"]: g for g in scorecard.build(store, ["poll"], NOW)["goals"]}
    assert goals["Returns"]["value"] is None and "Not measurable" in goals["Returns"]["note"]
    assert goals["Re-attempt success"]["value"] is None


def test_console_scorecard_endpoint_follows_the_tab(ops):  # noqa: F811
    browser, store, tms, fake = ops
    status, _ = browser.call("GET", "/api/console/scorecard?label=live")
    assert status == 401
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    status, body = browser.call("GET", "/api/console/scorecard?label=live")
    assert status == 200 and body["contacted"] >= 1 and "parts" in body["cost"]
    status, body = browser.call("GET", "/api/console/scorecard?label=demo")
    assert status == 200 and body["contacted"] == 0


def test_a_forgotten_takeover_does_not_blow_up_the_cost(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "poll")
    c, _ = begin(store, tms, fake)
    _src(store, c)
    t0 = NOW - timedelta(days=3)
    store.run("INSERT INTO events(tenant, awb, at, kind, detail) VALUES(?,?,?,?,?)", (tms.tenant, "AWB0001", t0.isoformat(), "takeover", "{}"))
    store.run("INSERT INTO messages(conversation_id, sender, text, created_at) VALUES(?,?,?,?)",
              (c, "person", "Hello, checking", (t0 + timedelta(minutes=2)).isoformat()))
    s = scorecard.build(store, ["poll"], NOW)
    assert s["cost"]["parts"][2]["count"] == 7.0                 # 2 minutes of work + 5, not 3 days


def test_the_desk_messages_cost_too(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "poll")
    c, _ = begin(store, tms, fake)
    _src(store, c)
    store.run("INSERT INTO messages(conversation_id, sender, text, created_at) VALUES(?,?,?,?)",
              (c, "person", "Hi", NOW.isoformat()))
    assert scorecard.build(store, ["poll"], NOW)["cost"]["parts"][0]["count"] == 2   # opening + the person's


def test_messaged_within_30_minutes_counts_every_failure_seen(store, tms, fake):
    from app import intake
    for awb in ("AWB0001", "AWB0002", "AWB0003"):
        intake.record(store, tms.tenant, tms.ndr(awb), "poll")
    store.run("UPDATE ndrs SET first_seen=?", ((NOW - timedelta(hours=2)).isoformat(),))
    c, _ = begin(store, tms, fake)
    _src(store, c)
    store.run("UPDATE ndrs SET first_seen=? WHERE awb='AWB0001'", ((NOW - timedelta(hours=2)).isoformat(),))
    goal = scorecard.build(store, ["poll"], NOW)["goals"][0]
    assert goal["name"] == "Messaged within 30 minutes" and goal["value"].endswith("of 3")


def test_over_the_limit_names_the_biggest_part(store, tms, fake):
    from app import intake
    intake.record(store, tms.tenant, tms.ndr("AWB0001"), "poll")
    c, _ = begin(store, tms, fake)
    _src(store, c)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    t0 = NOW - timedelta(hours=1)
    store.run("INSERT INTO events(tenant, awb, at, kind, detail) VALUES(?,?,?,?,?)", (tms.tenant, "AWB0001", t0.isoformat(), "takeover", "{}"))
    for i in range(0, 60, 2):
        store.run("INSERT INTO messages(conversation_id, sender, text, created_at) VALUES(?,?,?,?)",
                  (c, "person", "typing", (t0 + timedelta(minutes=i)).isoformat()))
    cost = scorecard.build(store, ["poll"], NOW)["cost"]
    assert cost["per_rescue_rupees"] > 10 and "desk minutes" in cost["over_limit"]
