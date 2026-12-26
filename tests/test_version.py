"""Feature E: /health says which commit is live, so the site can be matched with the repo."""
import pytest
from app import main


class Health:
    """Calls the /health handler directly (the CI has no HTTP test client installed)."""
    def __init__(self, app):
        self.endpoint = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/health")

    def get(self, path):
        body = self.endpoint()
        return type("R", (), {"json": lambda _self: body})()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("NDR_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(main, "STATIC", tmp_path / "static")
    (tmp_path / "static").mkdir()
    return Health(main.create_app(run_jobs=False)), tmp_path


def test_version_unknown_without_the_file(client):
    c, _ = client
    assert c.get("/health").json() == {"ok": True, "version": "unknown"}


def test_version_from_the_file(client):
    c, tmp = client
    (tmp / "VERSION").write_text("64000bd\n")
    assert c.get("/health").json()["version"] == "64000bd"


def test_version_never_echoes_anything_else(client):
    c, tmp = client
    (tmp / "VERSION").write_text("<script>alert(1)</script>")
    assert c.get("/health").json()["version"] == "unknown"


def test_update_script_writes_the_version():
    assert "git rev-parse --short HEAD > app/VERSION" in open("deploy/update.sh").read()
