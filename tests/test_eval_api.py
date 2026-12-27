"""The two /api/eval endpoints, called over real HTTP like the organisers will."""
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn

from app import config
from app.db import Store
from app.main import create_app
from tests.conftest import make_client
from tests.fake_tms import FakeClock, FakeTMS


class Server:
    """Start the real app with uvicorn on a free port, in a thread."""

    def __init__(self, app, behind_proxy=False):
        self.app = app
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        # behind_proxy: run like the Dockerfile does, trusting X-Forwarded-For from Caddy.
        self.server = uvicorn.Server(uvicorn.Config(app, port=self.port, log_level="warning",
                                                    proxy_headers=behind_proxy,
                                                    forwarded_allow_ips="*" if behind_proxy else None))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            time.sleep(0.01)

    def post(self, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(5)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_EVAL_HOOKS", True)
    clock = FakeClock()
    fake = FakeTMS(clock, key="tms_tester")
    app = create_app(store=Store(":memory:"), make_tms=lambda key: make_client(_keyed(fake, key), clock),
                     run_jobs=False)
    server = Server(app)
    yield server, fake
    server.stop()


def _keyed(fake, key):
    """The fake only accepts its own key, like the real TMS."""
    return fake if key == fake.key else _WrongKey()


class _WrongKey:
    key = "wrong"

    def __call__(self, *args):
        return 401, {}, {"error": {"code": "UNAUTHORIZED"}}


def test_start_returns_id_and_first_message(api):
    server, fake = api
    status, body = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    assert status == 200
    assert set(body) == {"conversation_id", "messages"}
    assert body["messages"] and set(body["messages"][0]) == {"text"}


def test_message_reply_comes_after_the_write(api):
    server, fake = api
    _, body = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    cid = body["conversation_id"]
    status, reply = server.post(f"/api/eval/conversations/{cid}/messages", {"text": "tomorrow evening"})
    assert status == 200 and set(reply) == {"messages"}
    server.post(f"/api/eval/conversations/{cid}/messages", {"text": "yes"})
    assert fake.bookings("AWB0001") == 1             # already written when the reply came back


def test_unknown_parcel_is_404(api):
    server, _ = api
    status, _ = server.post("/api/eval/conversations", {"awb": "NOPE", "tms_api_key": "tms_tester"})
    assert status == 404


def test_tms_down_is_503(api):
    server, fake = api
    fake.down = True
    status, _ = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    assert status == 503


def test_unknown_conversation_is_404(api):
    server, _ = api
    status, _ = server.post("/api/eval/conversations/nope/messages", {"text": "hi"})
    assert status == 404


def test_missing_field_is_rejected(api):
    server, _ = api
    status, _ = server.post("/api/eval/conversations", {"awb": "AWB0001"})
    assert status == 422


def test_endpoints_are_off_without_the_flag(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_EVAL_HOOKS", False)
    server = Server(create_app(store=Store(":memory:"), run_jobs=False))
    try:
        status, _ = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "x"})
        assert status == 404
    finally:
        server.stop()


def test_opted_out_in_the_tms_means_silence_from_the_start(api):
    server, fake = api
    fake.ships["AWB0002"]["opted_out"] = True
    _, body = server.post("/api/eval/conversations", {"awb": "AWB0002", "tms_api_key": "tms_tester"})
    assert body["messages"] == []


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"])
def test_api_docs_pages_are_off(api, path):
    server, _ = api
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.port}{path}", timeout=10) as resp:
            code = resp.status
    except urllib.error.HTTPError as e:
        code = e.code
    assert code == 404


def test_health_still_answers(api):
    server, _ = api
    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/health", timeout=10) as resp:
        assert resp.status == 200


def test_home_page_is_public_and_links_to_the_console_and_repo(api):
    server, _ = api
    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/", timeout=10) as resp:
        html = resp.read().decode()
    assert resp.status == 200 and 'href="/console?judge"' in html and "github.com/Repo-pr/ndr-rescue" in html
    assert not re.search(r"\b[6-9]\d{9}\b", html)          # no phone numbers


def test_home_page_claims_match_the_settings():
    """Every number the home page states about how the app runs comes from its settings."""
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "app/static/home.html").read_text(encoding="utf-8")
    assert f"every {config.POLL_EVERY_MIN} minutes" in html
    assert f"up to {config.CONTACT_PER_RUN} new customers a minute" in html    # the default; the demo server uses 0
    assert "every minute" not in html and "within minutes" not in html


@pytest.mark.parametrize("path", ["/favicon.ico", "/favicon.svg"])
def test_favicon_is_served(api, path):
    server, _ = api
    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}{path}", timeout=10) as resp:
        assert resp.status == 200 and b"<svg" in resp.read()

# ---- W1 and W2 (outside tester, round 1c): very long messages and half an emoji
@pytest.mark.parametrize("text", ["1" * 100_000, "kal shaam aana " * 7000, "near " * 20_000, "a," * 50_000,
                                  "कल शाम " * 15_000, ("House 9 MG Road near metro 560038, " * 3000)])
def test_a_very_long_message_is_answered_fast_in_the_same_shape(api, text):
    server, fake = api
    status, body = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    started = time.monotonic()
    status, body = server.post(f"/api/eval/conversations/{body['conversation_id']}/messages", {"text": text})
    assert status == 200 and set(body) == {"messages"}
    assert time.monotonic() - started < 2.0


def test_a_long_message_does_not_stop_others_being_answered(api):
    server, fake = api
    _, a = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    _, b = server.post("/api/eval/conversations", {"awb": "AWB0002", "tms_api_key": "tms_tester"})
    slow = threading.Thread(target=server.post, args=(f"/api/eval/conversations/{a['conversation_id']}/messages",
                                                       {"text": "1" * 200_000}))
    slow.start()
    started = time.monotonic()
    status, _ = server.post(f"/api/eval/conversations/{b['conversation_id']}/messages", {"text": "tomorrow evening"})
    slow.join()
    assert status == 200 and time.monotonic() - started < 2.0


@pytest.mark.parametrize("text", ["\ud800 hi", "tomorrow \udfff evening", "\ud83d", "yes \ud83d\ude00"])
def test_half_an_emoji_is_answered_not_an_error(api, text):
    server, fake = api
    _, body = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    status, reply = server.post(f"/api/eval/conversations/{body['conversation_id']}/messages", {"text": text})
    assert status == 200 and set(reply) == {"messages"} and reply["messages"]


@pytest.mark.parametrize("channel", ["chat", "try", "demo", "sample"])
def test_eval_messages_only_reach_chats_started_on_the_eval_address(api, channel):
    """EE2: a real customer's chat id (shown to judges in the console) must not be writable without a login."""
    server, fake = api
    _, body = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tester"})
    cid = body["conversation_id"]
    store = server.app.state.store
    store.change("UPDATE conversations SET channel=? WHERE id=?", (channel, cid))
    status, _ = server.post(f"/api/eval/conversations/{cid}/messages", {"text": "STOP"})
    assert status == 404
    assert store.rows("SELECT state FROM conversations WHERE id=?", (cid,))[0]["state"] != "opted_out"
