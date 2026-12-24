"""로그에 이메일·이름·토큰이 없고, 오류는 RFC 9457 형식이며
request_id가 이어지는지(SPEC 10, 11.2, 13)."""

import json
from typing import Any

import pytest
from fastapi import APIRouter

from .conftest import DEMO_PASSWORD, email


async def test_logs_have_no_email_name_or_token(
    make_client: Any, demo: dict[str, Any], capfd: pytest.CaptureFixture[str]
) -> None:
    """로그 검사 → 이메일, 이름, 토큰 없음(PLAN P3 필수 시험)"""
    capfd.readouterr()
    secrets: list[str] = [DEMO_PASSWORD, "invited-person-pw", "로그시험 회원"]
    c = await make_client()
    await c.login(email("member1", "a"), "wrong-password")
    r = await c.login(email("member1", "a"))
    secrets += [email("member1", "a"), r.json()["me"]["name"], r.json()["csrf_token"]]
    secrets.append(r.cookies.get("lbc_session") or c.http.cookies.get("lbc_session") or "")
    admin = await make_client(email("admin", "a"))
    inv = await admin.post(
        "/admin/users",
        {"email": "log.test@demo.invalid", "name": "로그시험 회원", "role": "member"},
    )
    token = inv.json()["token"]
    secrets += ["log.test@demo.invalid", token]
    newcomer = await make_client()
    await newcomer.http.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"password": "invited-person-pw"}
    )
    await c.get("/coach/members")  # 403
    await c.get("/me?email=" + email("member1", "a"))  # 쿼리 문자열도 남지 않는다

    out = capfd.readouterr().out
    lines = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
    assert lines, "구조화 로그가 하나도 없습니다"
    assert all("request_id" in x for x in lines if x.get("event") == "request")
    leaked = [s for s in secrets if s and s in out]
    assert leaked == []


async def test_problem_details_with_request_id(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client()
    r = await c.http.get("/api/v1/me", headers={"X-Request-ID": "req-12345678"})
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.headers["x-request-id"] == "req-12345678"
    body = r.json()
    assert {"type", "title", "status", "code", "request_id"} <= body.keys()
    assert body["request_id"] == "req-12345678"


async def test_validation_error_does_not_echo_input(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client()
    r = await c.http.post(
        "/api/v1/auth/login", json={"email": "not-an-email", "password": "secret-value-123"}
    )
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert "not-an-email" not in r.text and "secret-value-123" not in r.text


async def test_unknown_route_and_unhandled_error(app: Any) -> None:
    from httpx import ASGITransport, AsyncClient

    boom = APIRouter()

    @boom.get("/api/v1/_boom")
    async def _boom() -> None:
        raise RuntimeError("contains private@demo.invalid")

    app.include_router(boom)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as h:
        r = await h.get("/api/v1/nothing-here")
        assert r.status_code == 404 and r.json()["code"] == "not_found"
        r = await h.get("/api/v1/_boom")
        assert r.status_code == 500
        assert r.json()["code"] == "internal_error" and r.json()["request_id"]
        assert "private@demo.invalid" not in r.text
