"""D5: the sample desk: made-up customers, labelled, never mixed with live."""
import pytest

from app import sample_desk, tms as tms_module
from app.db import Store
from tests.test_console import _conv, judge, ops  # noqa: F401

LOGIN = {"password": "right-password"}


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the sample desk must never use the network")
    monkeypatch.setattr(tms_module, "urllib_transport", boom)


def test_it_is_made_once_through_the_real_agent_without_the_network(no_network):
    store = Store(":memory:")
    assert sample_desk.ensure(store) is True
    assert sample_desk.ensure(store) is False                     # only once
    states = {r["awb"]: r["state"] for r in store.rows("SELECT awb, state FROM conversations")}
    assert len(states) == len(sample_desk.SAMPLES)
    assert states["SAMPLE005"] == "human" and states["SAMPLE007"] == "opted_out"
    assert states["SAMPLE006"] == "done"
    assert all(r["chat_token"] is None for r in store.rows("SELECT chat_token FROM conversations"))
    assert {r["source"] for r in store.rows("SELECT source FROM ndrs")} == {"sample"}


def test_samples_have_their_own_tab_and_never_count_as_live(ops, no_network):  # noqa: F811
    browser, store, tms, fake = ops
    sample_desk.ensure(store)
    browser.call("POST", "/api/console/login", LOGIN)
    live = [r["awb"] for r in browser.call("GET", "/api/console/ndrs?label=live&status=all")[1]]
    sample = [r["awb"] for r in browser.call("GET", "/api/console/ndrs?label=sample&status=all")[1]]
    assert not any(a.startswith("SAMPLE") for a in live)
    assert len(sample) == len(sample_desk.SAMPLES) and all(a.startswith("SAMPLE") for a in sample)
    m = browser.call("GET", "/api/console/metrics")[1]
    assert m["sample"]["contacted"] == len(sample_desk.SAMPLES)
    assert m["live"]["contacted"] == 4                             # unchanged by the samples


def test_nobody_can_act_on_a_sample_chat(ops, no_network):  # noqa: F811
    browser, store, tms, fake = ops
    sample_desk.ensure(store)
    browser.call("POST", "/api/console/login", LOGIN)
    c = _conv(store, "SAMPLE001")
    assert browser.call("POST", f"/api/console/conversations/{c}/takeover")[0] == 409
    status, body = browser.call("GET", f"/api/console/conversations/{c}/compare")
    assert body["ok"] is False and "made up" in body["error"]


def test_the_reminder_job_leaves_samples_alone(no_network):
    from app import agent
    store = Store(":memory:")
    sample_desk.ensure(store)
    before = store.rows("SELECT COUNT(*) n FROM messages")[0]["n"]
    from datetime import datetime, timedelta
    from app.dates import IST
    later = datetime.now(IST).replace(hour=12) + timedelta(days=2)
    agent.nudge(store, now=later, remind_after=0, handoff_after=0)
    assert store.rows("SELECT COUNT(*) n FROM messages")[0]["n"] == before
