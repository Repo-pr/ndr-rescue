"""Feature E: /health says which commit is live, so the site can be matched with the repo."""
import pytest
from fastapi.testclient import TestClient
from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("NDR_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(main, "STATIC", tmp_path / "static")
    (tmp_path / "static").mkdir()
    return TestClient(main.create_app()), tmp_path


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
