"""The ops console API, over real HTTP with the login cookie."""
import http.cookiejar
import json
import urllib.error
import urllib.request

import pytest

from app import agent, auth, config, intake
from app.db import Store
from app.main import create_app
from app.tms import RateLimiter
from tests.conftest import make_client
from tests.fake_tms import FakeClock, FakeTMS
from tests.test_eval_api import Server


class Browser:
    """Keeps cookies between calls, like a real browser."""

    def __init__(self, port):
        self.port = port
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")


@pytest.fixture
def ops(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "right-password")
    auth._failures.clear()
    clock = FakeClock()
    fake = FakeTMS(clock, awbs=4)
    fake.ndrs["AWB0002"]["cod_amount"] = 1999
    store = Store(":memory:")
    tms = make_client(fake, clock)
    server = Server(create_app(store=store, make_tms=lambda key: tms, run_jobs=False))
    intake.poll(store, tms, RateLimiter(limit=1000, clock=clock.now, sleep=clock.sleep))
    intake.contact_next(store, tms, limit=10)
    browser = Browser(server.port)
    yield browser, store, tms, fake
    server.stop()


def _conv(store, awb):
    return store.rows("SELECT id FROM conversations WHERE awb=?", (awb,))[0]["id"]


def test_everything_needs_login(ops):
    browser, *_ = ops
    for path in ("/api/console/ndrs", "/api/console/metrics", "/api/console/queue"):
        assert browser.call("GET", path)[0] == 401


def test_wrong_password_and_lockout(ops):
    browser, *_ = ops
    for _ in range(5):
        assert browser.call("POST", "/api/console/login", {"password": "guess"})[0] == 401
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 429


def test_no_password_set_means_no_login(ops, monkeypatch):
    browser, *_ = ops
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    assert browser.call("POST", "/api/console/login", {"password": ""})[0] == 401


def test_list_is_most_rupees_first_and_filters_work(ops):
    browser, store, *_ = ops
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    status, rows = browser.call("GET", "/api/console/ndrs?label=live")
    assert status == 200 and rows[0]["awb"] == "AWB0002" and rows[0]["label"] == "live"
    _, rows = browser.call("GET", "/api/console/ndrs?q=0003")
    assert [r["awb"] for r in rows] == ["AWB0003"]
    _, rows = browser.call("GET", "/api/console/ndrs?label=demo")
    assert rows == []                                         # no fake rows


def test_metrics_count_a_real_rescue(ops):
    browser, store, tms, _ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow evening")
    agent.handle(store, tms, c, "yes")
    _, m = browser.call("GET", "/api/console/metrics")
    assert m["live"]["contacted"] == 4 and m["live"]["rescued"] == 1 and m["live"]["rescued_pct"] == 25.0
    assert m["live"]["median_minutes_to_resolve"] is not None
    assert m["tester"]["contacted"] == 0 and m["demo"]["contacted"] == 0


def test_conversation_shows_why_and_never_the_key(ops):
    browser, store, tms, _ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow evening")
    status, d = browser.call("GET", f"/api/console/conversations/{c}")
    assert status == 200 and "tms_key" not in d["conversation"]
    assert tms.key not in json.dumps(d)
    assert any(m["note"] for m in d["messages"] if m["sender"] == "agent")
    assert d["summary"] and any("Customer last said" in line for line in d["summary"])


def test_takeover_silences_agent_then_handback(ops):
    browser, store, tms, _ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    assert browser.call("POST", f"/api/console/conversations/{c}/messages", {"text": "hi"})[0] == 409
    assert browser.call("POST", f"/api/console/conversations/{c}/takeover")[0] == 200
    assert agent.handle(store, tms, c, "tomorrow evening") == []          # the person answers now
    assert browser.call("POST", f"/api/console/conversations/{c}/messages", {"text": "I'll fix it"})[0] == 200
    _, q = browser.call("GET", "/api/console/queue")
    assert [x["id"] for x in q["chats"]] == [c]
    assert browser.call("POST", f"/api/console/conversations/{c}/handback")[0] == 200
    assert agent.handle(store, tms, c, "tomorrow evening")                 # the agent answers again


def test_correcting_a_wrong_reschedule(ops):
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow morning")
    agent.handle(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["next_attempt"]["slot"] == "morning"
    assert browser.call("POST", f"/api/console/conversations/{c}/correct",
                        {"date": "2026-12-24", "slot": "evening", "reason": ""})[0] == 422
    status, r = browser.call("POST", f"/api/console/conversations/{c}/correct",
                             {"date": "2026-12-24", "slot": "evening", "reason": "customer said evening on the call"})
    assert status == 200 and r["result"] == "done"
    assert fake.ships["AWB0001"]["next_attempt"] == {"date": "2026-12-24", "slot": "evening"}
    rows = store.rows("SELECT status FROM outbox WHERE awb='AWB0001' AND action='reattempt' ORDER BY id")
    assert [x["status"] for x in rows] == ["superseded", "done"]
    _, d = browser.call("GET", f"/api/console/conversations/{c}")
    assert d["messages"][-1]["sender"] == "person"                         # the customer was told
    corr = [i for i in d["timeline"] if i["kind"] == "correction"][0]
    assert corr["reason"] == "customer said evening on the call" and corr["replaced"][0]["slot"] == "morning"


def test_correction_waits_for_a_write_on_its_way(ops):
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow morning")
    fake.down = True
    tms.max_tries = 1
    agent.handle(store, tms, c, "yes")                                      # stays pending
    fake.down = False
    _, r = browser.call("POST", f"/api/console/conversations/{c}/correct",
                        {"date": "2026-12-24", "slot": "evening", "reason": "x"})
    assert r == {"result": "conflict", "code": "WRITE_ON_ITS_WAY"}


def test_console_page_is_served(ops):
    browser, *_ = ops
    req = urllib.request.Request(f"http://127.0.0.1:{browser.port}/console")
    with urllib.request.urlopen(req, timeout=10) as resp:
        assert resp.status == 200 and b"Ops console" in resp.read()


# ---------------------------------------------------------------- judge login
@pytest.fixture
def judge(ops, monkeypatch):
    monkeypatch.setattr(config, "JUDGE_PASSWORD", "judge-password-1")
    browser, store, tms, fake = ops
    assert browser.call("POST", "/api/console/login", {"password": "judge-password-1"}) == (200, {"ok": True, "role": "judge"})
    return ops


def test_judge_can_look_at_everything(judge):
    browser, store, *_ = judge
    assert browser.call("GET", "/api/console/me") == (200, {"role": "judge", "guest": False, "hide_tester": False})
    for path in ("/api/console/ndrs", "/api/console/metrics", "/api/console/queue", "/api/console/brands",
                 f"/api/console/conversations/{_conv(store, 'AWB0001')}"):
        assert browser.call("GET", path)[0] == 200


def test_judge_cannot_change_brand_settings(judge):
    browser, store, *_ = judge
    body = {"tone": "formal", "actions": ["reattempt"], "languages": ["en"]}
    assert browser.call("POST", "/api/console/brands/Plum", body)[0] == 403
    assert store.rows("SELECT COUNT(*) n FROM brands")[0]["n"] == 0


def test_judge_cannot_touch_a_live_customers_chat(judge):
    browser, store, *_ = judge
    c = _conv(store, "AWB0001")                                  # a live chat (channel chat)
    assert browser.call("POST", f"/api/console/conversations/{c}/takeover")[0] == 403
    assert browser.call("POST", f"/api/console/conversations/{c}/correct",
                        {"date": "2026-12-24", "slot": "evening", "reason": "x"})[0] == 403


def test_judge_can_act_on_a_demo_chat(judge):
    browser, store, tms, _ = judge
    conv_id, _ = agent.start(store, tms, tms.ndr("AWB0003"), channel="demo")
    assert browser.call("POST", f"/api/console/conversations/{conv_id}/takeover")[0] == 200
    assert browser.call("POST", f"/api/console/conversations/{conv_id}/messages", {"text": "Hi from the desk"})[0] == 200


def test_ops_can_still_change_brand_settings(ops):
    browser, store, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    body = {"tone": "formal", "actions": ["reattempt"], "languages": ["en"]}
    assert browser.call("POST", "/api/console/brands/Plum", body)[0] == 200


def test_no_judge_password_means_no_judge_login(ops, monkeypatch):
    browser, *_ = ops
    monkeypatch.setattr(config, "JUDGE_PASSWORD", "")
    assert browser.call("POST", "/api/console/login", {"password": ""})[0] == 401


def test_a_judge_cookie_edited_to_say_ops_is_refused():
    token = auth.make_token("judge")
    expiry, _, sig = token.split(".")
    assert auth.role_of(token) == "judge"
    assert auth.role_of(f"{expiry}.ops.{sig}") is None


def test_rescued_is_always_part_of_resolved(ops):
    """Screen review: a fixed address counted as rescued while the chat was
    still open, so Rescued could be higher than Resolved."""
    browser, store, tms, _ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0002")
    agent.handle(store, tms, c, "tomorrow evening")
    agent.handle(store, tms, c, "yes")
    store.change("UPDATE conversations SET state='open' WHERE id=?", (c,))   # chat goes on after the write
    _, m = browser.call("GET", "/api/console/metrics")
    assert m["live"]["rescued"] == 1 and m["live"]["resolved"] >= m["live"]["rescued"]


def test_session_answers_without_login(ops):
    browser, *_ = ops
    assert browser.call("GET", "/api/console/session") == (200, {"role": None, "open_judge": True})
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    assert browser.call("GET", "/api/console/session") == (200, {"role": "ops", "open_judge": True})


def test_demo_still_works_when_the_sandbox_cannot_make_a_parcel(ops, monkeypatch):
    browser, store, tms, fake = ops
    from app import config, try_chat
    monkeypatch.setattr(config, "TMS_API_KEY", "some-key")
    try_chat._by_visitor.clear(); try_chat._all.clear()
    fake.down = True                                          # the sandbox answers nothing
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    status, d = browser.call("POST", "/api/console/demo", {"reason": "CUSTOMER_NOT_REACHABLE", "language": "hi"})
    assert status == 200 and d["made_up"] is True and d["chat_path"].startswith("/c/") and "made-up" in d["message"]
    token = d["chat_path"].split("/")[-1]
    status, view = browser.call("GET", f"/api/chat/{token}")
    assert status == 200 and view["try"] is True


def test_sample_desk_shows_second_failures_and_new_parts():
    from app import sample_desk
    store = Store(":memory:")
    sample_desk.ensure(store)
    assert store.rows("SELECT attempt_no FROM ndrs WHERE awb='SAMPLE009'")[0]["attempt_no"] == 2
    note = store.rows("SELECT payload FROM outbox WHERE awb='SAMPLE009' AND status='done'")[0]["payload"]
    assert "call the customer before coming" in note
    assert store.rows("SELECT 1 FROM outbox WHERE awb='SAMPLE010' AND action='address' AND status='done'")


def test_sample_desk_adds_new_samples_to_an_old_database():
    from app import sample_desk
    store = Store(":memory:")
    old = sample_desk.SAMPLES
    try:
        sample_desk.SAMPLES = old[:8]
        sample_desk.ensure(store)
    finally:
        sample_desk.SAMPLES = old
    assert sample_desk.ensure(store) is True                     # the two new ones are added
    assert store.rows("SELECT COUNT(*) n FROM ndrs WHERE source='sample'")[0]["n"] == len(old)
    assert sample_desk.ensure(store) is False


def test_correcting_to_the_same_slot_sends_nothing_and_says_no_sorry(ops):
    """Round 44 GG1: a correction to the slot already booked, or the same correction pressed twice."""
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow morning")
    agent.handle(store, tms, c, "yes")
    before = fake.bookings("AWB0001")
    status, r = browser.call("POST", f"/api/console/conversations/{c}/correct",
                             {"date": "2026-12-24", "slot": "morning", "reason": "checking"})
    assert status == 200 and r["result"] == "unchanged" and r["code"] == "ALREADY_BOOKED"
    assert fake.bookings("AWB0001") == before
    browser.call("POST", f"/api/console/conversations/{c}/correct", {"date": "2026-12-24", "slot": "evening", "reason": "call"})
    _, r2 = browser.call("POST", f"/api/console/conversations/{c}/correct", {"date": "2026-12-24", "slot": "evening", "reason": "call"})
    assert r2["result"] == "unchanged" and fake.bookings("AWB0001") == before + 1
    _, d = browser.call("GET", f"/api/console/conversations/{c}")
    assert sum(1 for m in d["messages"] if m["sender"] == "person") == 1     # one apology, not two


def test_a_correction_waits_for_the_chats_lock(ops):
    """Round 41 EE5: the desk's correction takes the same per-chat lock as the agent."""
    import threading
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow morning")
    agent.handle(store, tms, c, "yes")
    lock = agent._lock(c)
    lock.acquire()
    done = []
    t = threading.Thread(target=lambda: done.append(browser.call("POST", f"/api/console/conversations/{c}/correct",
                                                                 {"date": "2026-12-24", "slot": "evening", "reason": "call"})))
    t.start()
    t.join(1.0)
    assert not done                                      # still waiting for the chat
    lock.release()
    t.join(5.0)
    assert done and done[0][1]["result"] == "done"
