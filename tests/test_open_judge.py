"""The judge view with no password: open to look at, but never the organisers' test chats, and never a change."""
import http.cookiejar
import json
import urllib.error
import urllib.request

import pytest

from app import agent, auth, config, dates, intake
from app.db import Store
from app.main import create_app
from tests.conftest import make_client
from tests.fake_tms import FakeClock, FakeTMS
from tests.test_eval_api import Server

SECRET = "hidden tester words zzz"


class Reply:
    def __init__(self, status, body):
        self.status_code, self.text = status, body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.text)


class Web:
    """A browser with its own cookies, over real HTTP."""

    def __init__(self, server):
        self.base = f"http://127.0.0.1:{server.port}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def _call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method, headers={"Content-Type": "application/json"},
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with self.opener.open(req, timeout=30) as resp:
                return Reply(resp.status, resp.read())
        except urllib.error.HTTPError as e:
            return Reply(e.code, e.read())

    def get(self, path):
        return self._call("GET", path)

    def post(self, path, json=None):
        return self._call("POST", path, json or {})


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "right-password")
    monkeypatch.setattr(config, "JUDGE_PASSWORD", "judge-password")
    monkeypatch.setattr(config, "OPEN_JUDGE", True)
    monkeypatch.setattr(config, "TESTER_CHATS_OPEN_FROM", "2099-01-01T00:00:00+05:30")      # submissions still open
    auth._guest_uses.clear()
    auth._failures.clear()
    clock = FakeClock()
    fake = FakeTMS(clock, awbs=4)
    fake.today = dates.now_ist().date()
    store, tms = Store(":memory:"), make_client(fake, clock)
    app = create_app(store=store, make_tms=lambda key: tms, run_jobs=False)
    ids = {}
    for awb, source, channel in (("AWB0000", "eval", "eval"), ("AWB0001", "poll", "chat"), ("AWB0002", "demo", "demo")):
        ndr = tms.ndr(awb)
        intake.record(store, tms.tenant, ndr, source)
        ids[source], _ = agent.start(store, tms, ndr, channel=channel)
        store.change("UPDATE ndrs SET conversation_id=? WHERE awb=?", (ids[source], awb))
        agent.handle(store, tms, ids[source], SECRET if source == "eval" else "my number is 9812345678")
    store.change("UPDATE conversations SET state='human' WHERE id=?", (ids["eval"],))
    server = Server(app)
    yield server, ids
    server.stop()


def guest(app):
    web = Web(app)
    assert web.post("/api/console/judge").status_code == 200
    return web


def test_a_visitor_gets_the_judge_view(world):
    web = guest(world[0])
    assert web.get("/api/console/me").json() == {"role": "judge", "guest": True, "hide_tester": True}
    assert [r["awb"] for r in web.get("/api/console/ndrs?label=live&status=all").json()] == ["AWB0001"]


def test_nothing_shows_the_testers_chats(world):
    """Every place that lists or opens a chat."""
    app, ids = world
    web = guest(app)
    one = f"/api/console/conversations/{ids['eval']}"
    for path in (one, one + "/compare", one + "/what-happened"):
        assert web.get(path).status_code == 403, path
    for path in ("ndrs", "activity", "where-it-works", "scorecard", "report", "report.csv", "attempt-check"):
        assert web.get(f"/api/console/{path}?label=tester").status_code == 403, path
    for path in ("ndrs?status=all", "ndrs?status=all&label=", "ndrs?status=all&q=AWB0000", "queue", "attempt-check", "activity",
                 "activity?label=Tester", "activity?label=x&label=live", "where-it-works", "ndrs?label=live&label=tester"):
        reply = web.get(f"/api/console/{path}")
        assert "AWB0000" not in reply.text and SECRET not in reply.text and ids["eval"] not in reply.text, path


def test_after_submissions_close_judges_find_their_tests_with_no_password(world, monkeypatch):
    app, ids = world
    monkeypatch.setattr(config, "TESTER_CHATS_OPEN_FROM", "2026-01-01T00:00:00+05:30")
    web = guest(app)
    assert web.get("/api/console/me").json()["hide_tester"] is False
    assert [r["awb"] for r in web.get("/api/console/ndrs?label=tester&status=all").json()] == ["AWB0000"]
    chat = web.get(f"/api/console/conversations/{ids['eval']}")
    assert chat.status_code == 200 and "tms_key" not in chat.text
    assert web.post(f"/api/console/conversations/{ids['eval']}/takeover").status_code == 403


def test_the_opening_moment_is_midnight_in_india():
    from datetime import datetime
    assert not auth.tester_chats_open(datetime.fromisoformat("2026-12-27T23:59:59+05:30"))
    assert auth.tester_chats_open(datetime.fromisoformat("2026-12-28T00:00:00+05:30"))


def test_the_judge_password_still_shows_them(world):
    app, ids = world
    web = Web(app)
    web.post("/api/console/login", json={"password": "judge-password"})
    assert web.get(f"/api/console/conversations/{ids['eval']}").status_code == 200
    web.post("/api/console/judge")                         # opening the free view never lowers a real login
    assert web.get("/api/console/me").json() == {"role": "judge", "guest": False, "hide_tester": False}


def test_a_visitor_changes_nothing(world):
    app, ids = world
    web = guest(app)
    live = f"/api/console/conversations/{ids['poll']}"
    for path, body in ((live + "/takeover", {}), (live + "/messages", {"text": "hi"}), (live + "/reveal", {"reason": "just looking"}),
                       (live + "/correct", {"date": "2026-12-30", "slot": "morning", "reason": "x"}),
                       ("/api/console/pause", {"paused": True}),
                       ("/api/console/brands/boAt", {"tone": "formal", "actions": ["reattempt"], "languages": ["en"]})):
        assert web.post(path, json=body).status_code == 403, path
    assert "9812345678" not in web.get(live).text


def test_a_visitor_can_start_only_so_many_demos(world, monkeypatch):
    app, _ = world
    monkeypatch.setattr(config, "TMS_API_KEY", "k")
    monkeypatch.setitem(auth.GUEST_LIMITS, "demo", (2, 60))
    web = guest(app)
    codes = [web.post("/api/console/demo", json={}).status_code for _ in range(4)]
    assert codes == [200, 200, 429, 429]


def test_it_can_be_switched_off(world, monkeypatch):
    monkeypatch.setattr(config, "OPEN_JUDGE", False)
    web = Web(world[0])
    assert web.post("/api/console/judge").status_code == 403
    assert web.get("/api/console/ndrs").status_code == 401


def test_a_guest_cookie_cannot_be_made_into_a_desk_cookie(world):
    token = auth.make_token("guest")
    assert auth.role_of(token) == "guest" and auth.role_of(token.replace("guest", "ops")) is None
