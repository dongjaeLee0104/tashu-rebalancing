"""배포용 비밀번호: APP_PASSWORD 가 있으면 화면·API 모두 잠기고, /api/health 만 열린다."""
import base64

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app


def basic(user: str, pw: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "APP_USER", "tashu")
    monkeypatch.setattr(config, "APP_PASSWORD", "비밀-123")
    with TestClient(app) as c:
        yield c


def test_locked_without_password(client):
    r = client.get("/api/meta")
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith("Basic")


def test_wrong_password(client):
    assert client.get("/api/meta", headers=basic("tashu", "틀림")).status_code == 401
    assert client.get("/api/meta", headers=basic("other", "비밀-123")).status_code == 401
    assert client.get("/api/meta", headers={"Authorization": "Basic !!!"}).status_code == 401


def test_right_password(client):
    assert client.get("/api/meta", headers=basic("tashu", "비밀-123")).status_code == 200


def test_health_open(client):
    assert client.get("/api/health").status_code == 200


def test_open_when_no_password(monkeypatch):
    monkeypatch.setattr(config, "APP_PASSWORD", "")
    with TestClient(app) as c:
        assert c.get("/api/meta").status_code == 200


def test_frontend_served(client):
    if not (config.FRONTEND_DIST / "index.html").exists():
        pytest.skip("frontend/dist 없음")
    assert client.get("/").status_code == 401
    r = client.get("/", headers=basic("tashu", "비밀-123"))
    assert r.status_code == 200 and "<div id=\"root\">" in r.text
