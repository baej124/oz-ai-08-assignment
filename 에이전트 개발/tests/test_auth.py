"""로그인, 토큰, 권한 (SPEC 9.1)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from api import auth
from api.config import ConfigError, Settings
from api.main import create_app
from tests.conftest import ADMIN_PW, VIEWER_PW


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def login(client, user="admin", pw=ADMIN_PW):
    return client.post("/api/auth/login", json={"username": user, "password": pw})


def test_login_success(client) -> None:
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "admin" and body["expires_in"] == 8 * 3600
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["username"] == "admin"


def test_login_failure_same_message(client) -> None:
    a = login(client, pw="wrong")
    b = login(client, user="nobody", pw="wrong")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    assert a.json()["error"]["message"] == "아이디나 비밀번호가 맞지 않습니다."


def test_no_token_401(client) -> None:
    for path in ("/api/robots", "/api/logs", "/api/map", "/api/metrics", "/api/auth/me"):
        r = client.get(path)
        assert r.status_code == 401, path
        assert r.json()["error"]["code"] == "unauthorized"


def test_bad_token_401(client) -> None:
    r = client.get("/api/robots", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401


def test_expired_token(settings, client) -> None:
    p = auth.Principal(1, "admin", "admin")
    token, _ = auth.issue_token(settings.jwt_secret, p, hours=-1 / 3600)
    time.sleep(0.01)
    r = client.get("/api/robots", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_expired"


def test_viewer_cannot_command(client) -> None:
    tok = login(client, "viewer", VIEWER_PW).json()["access_token"]
    r = client.post(
        "/api/robots/go1-a/commands",
        json={"action": "stop"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["message"] == "조회자 계정은 명령을 보낼 수 없습니다."
    r = client.post("/api/demo/reset", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403


def test_password_stored_as_hash(client, settings) -> None:
    from sqlmodel import Session, select

    from api import db

    with Session(client.app.state.engine) as s:
        users = s.exec(select(db.User)).all()
    assert {u.role for u in users} == {"admin", "viewer"}
    for u in users:
        assert u.password_hash.startswith("$2")
        assert ADMIN_PW not in u.password_hash


def test_dashboard_ws_requires_auth(client) -> None:
    with client.websocket_connect("/ws/dashboard") as ws:
        ws.send_json({"type": "auth", "token": "nope"})
        assert ws.receive_json() == {"type": "error", "code": "unauthorized"}


def test_device_ws_rejects_bad_token(client) -> None:
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/ws/device/go1-a", headers={"Authorization": "Bearer wrong"}
        ) as ws:
            ws.receive_text()


def test_config_refuses_empty_secrets() -> None:
    with pytest.raises(ConfigError) as e:
        Settings.from_env({"JWT_SECRET": "", "ADMIN_PASSWORD": "", "DEVICE_TOKENS": "go1-a:"})
    text = str(e.value)
    assert "JWT_SECRET" in text and "ADMIN_PASSWORD" in text and "go1-a" in text
