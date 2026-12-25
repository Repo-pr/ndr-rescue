"""E5: the home page "try it" chat: no login, no real parcel, rate limited."""
import json
import urllib.error
import urllib.request

import pytest

from app import tms as tms_module, try_chat
from app.db import Store
from app.main import create_app
from tests.test_eval_api import Server


@pytest.fixture
def site(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a try chat must never call a real TMS")
    monkeypatch.setattr(tms_module, "urllib_transport", boom)
    try_chat._by_visitor.clear(); try_chat._all.clear()
    store = Store(":memory:")
    server = Server(create_app(store=store, make_tms=lambda key: (_ for _ in ()).throw(AssertionError("no TMS")),
                               run_jobs=False))
    yield server, store
    server.stop()


def call(server, method, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{server.port}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def test_anyone_can_try_a_chat_and_book_on_the_made_up_tms(site):
    server, store = site
    status, body = call(server, "POST", "/api/try", {"reason": "CUSTOMER_NOT_REACHABLE", "language": "hinglish"})
    assert status == 200 and body["chat_path"].startswith("/c/")
    token = body["chat_path"].split("/")[-1]
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "kal shaam ko"})
    status, view = call(server, "POST", f"/api/chat/{token}/messages", {"text": "haan"})
    assert status == 200
    assert store.rows("SELECT status FROM outbox")[0]["status"] == "done"          # saved on the made-up TMS
    assert store.rows("SELECT source FROM ndrs")[0]["source"] == "try"


def test_twenty_an_hour_per_visitor(site):
    server, store = site
    n = try_chat.PER_VISITOR_HOUR
    assert n == 20                                 # a judge trying every reason and language isn't locked out
    codes = [call(server, "POST", "/api/try", {"reason": "COD_NOT_READY", "language": "en"})[0] for _ in range(n + 1)]
    assert codes == [200] * n + [429]
    status, body = call(server, "POST", "/api/try", {"reason": "COD_NOT_READY", "language": "en"})
    assert "sample chats" in body["detail"]


def test_a_day_limit_for_the_whole_site():
    try_chat._by_visitor.clear(); try_chat._all.clear()
    assert all(try_chat.allowed(f"v{i}", now=1000.0 + i) for i in range(try_chat.PER_DAY))
    assert try_chat.allowed("someone-new", now=2000.0) is False


def test_bad_choices_are_refused(site):
    server, _ = site
    assert call(server, "POST", "/api/try", {"reason": "DROP TABLE", "language": "en"})[0] == 422


def test_try_chats_are_not_counted_in_the_console(site, monkeypatch):
    from app import auth, config
    server, store = site
    call(server, "POST", "/api/try", {"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"})
    from tests.test_console import Browser
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "right-password"); auth._failures.clear()
    b = Browser(server.port)
    b.call("POST", "/api/console/login", {"password": "right-password"})
    m = b.call("GET", "/api/console/metrics")[1]
    assert all(m[lab]["contacted"] == 0 for lab in ("live", "tester", "demo", "sample"))


def test_old_try_chats_are_deleted():
    from datetime import datetime, timedelta, timezone
    store = Store(":memory:")
    try_chat.create(store, "CUSTOMER_NOT_REACHABLE", "en")
    later = datetime.now(timezone.utc) + timedelta(days=2)
    assert try_chat.clean_old(store, now=later) == 1
    for table in ("conversations", "ndrs", "messages"):
        assert store.rows(f"SELECT COUNT(*) n FROM {table}")[0]["n"] == 0


def test_the_browser_call_demo_is_the_same_chat_with_a_label(site):
    server, store = site
    status, body = call(server, "POST", "/api/try", {"reason": "CUSTOMER_NOT_REACHABLE", "language": "hi"})
    token = body["chat_path"].split("/")[-1]
    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/call/{token}", timeout=10) as r:
        page = r.read().decode()
    assert "Browser call demo, not a real phone call" in page
    assert "getUserMedia" not in page                                   # no microphone
    status, view = call(server, "POST", f"/api/chat/{token}/messages", {"text": "person"})   # keypad 9
    assert store.rows("SELECT state FROM conversations")[0]["state"] == "human"
