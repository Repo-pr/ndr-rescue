"""The TMS webhook, over real HTTP."""
import pytest

from app import config
from app.db import Store
from app.main import create_app
from tests.conftest import make_client
from tests.fake_tms import FakeClock, FakeTMS
from tests.test_eval_api import Server


@pytest.fixture
def hook(monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_TOKEN", "s3cret-token")
    monkeypatch.setattr(config, "TMS_API_KEY", "tms_test")
    clock = FakeClock()
    fake = FakeTMS(clock, awbs=3)
    store = Store(":memory:")
    server = Server(create_app(store=store, make_tms=lambda key: make_client(fake, clock), run_jobs=False))
    yield server, fake, store
    server.stop()


def test_wrong_token_is_404(hook):
    server, _, store = hook
    status, _ = server.post("/api/tms/webhook/guess", {"awb": "AWB0001"})
    assert status == 404
    assert store.rows("SELECT COUNT(*) n FROM ndrs")[0]["n"] == 0


def test_new_ndr_then_repeat(hook):
    server, _, store = hook
    assert server.post("/api/tms/webhook/s3cret-token", {"event": "ndr.created", "data": {"awb": "AWB0001"}}) \
        == (200, {"ok": True, "new": True})
    assert server.post("/api/tms/webhook/s3cret-token", {"awb": "AWB0001"}) == (200, {"ok": True, "new": False})
    assert store.rows("SELECT COUNT(*) n FROM ndrs")[0]["n"] == 1


def test_tms_down_still_answers_200(hook):
    server, fake, _ = hook
    fake.down = True
    status, body = server.post("/api/tms/webhook/s3cret-token", {"awb": "AWB0001"})
    assert status == 200 and body["ok"] is False


def test_no_token_configured_means_webhook_is_off(hook, monkeypatch):
    server, _, _ = hook
    monkeypatch.setattr(config, "WEBHOOK_TOKEN", "")
    status, _ = server.post("/api/tms/webhook/", {"awb": "AWB0001"})
    assert status == 404
