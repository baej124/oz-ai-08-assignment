"""로그인, 세션 쿠키, CSRF, Origin, 시도 제한, 초대, 비활성화(SPEC 11.2)."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .conftest import DEMO_PASSWORD, email


async def test_login_sets_httponly_cookie_and_me(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client()
    r = await c.login(email("member1", "a"))
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(x for x in cookies if x.startswith("lbc_session="))
    assert (
        "HttpOnly" in session_cookie
        and "SameSite=lax" in session_cookie
        and "Path=/api" in session_cookie
    )
    assert any(x.startswith("lbc_csrf=") and "HttpOnly" not in x for x in cookies)
    me = (await c.get("/me")).json()
    assert me["role"] == "member"
    assert me["org"]["id"] == str(demo["a"].org_id)
    assert {x["type"] for x in me["consents"]} == {"service", "health"}


async def test_wrong_password_and_unknown_account_look_the_same(
    make_client: Any, demo: dict[str, Any]
) -> None:
    c = await make_client()
    r1 = await c.login(email("member1", "a"), "wrong-password")
    r2 = await c.login("nobody@demo.invalid", "wrong-password")
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["code"] == r2.json()["code"] == "invalid_credentials"


async def test_login_rate_limit(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client()
    for _ in range(5):
        assert (await c.login(email("coach", "a"), "wrong-password")).status_code == 401
    r = await c.login(email("coach", "a"))  # 맞는 비밀번호도 잠시 막힌다
    assert r.status_code == 429
    assert r.json()["code"] == "too_many_attempts"
    assert int(r.headers["retry-after"]) > 0


async def test_state_change_needs_csrf_token(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    c.csrf = None
    r = await c.post("/sessions", {"engine_version": "test"})
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed"
    r = await c.post("/sessions", {"engine_version": "test"}, headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403


async def test_foreign_origin_is_rejected(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    r = await c.post(
        "/sessions", {"engine_version": "t"}, headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403 and r.json()["code"] == "origin_not_allowed"
    r = await c.http.post(
        "/api/v1/auth/login",
        json={"email": email("member1", "a"), "password": DEMO_PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403


async def test_logout_ends_session(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    assert (await c.post("/auth/logout")).status_code == 204
    assert (await c.get("/me")).status_code == 401


async def test_requests_without_login(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client()
    r = await c.get("/me")
    assert r.status_code == 401 and r.json()["code"] == "not_authenticated"


async def test_invitation_flow_and_disable(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    admin = await make_client(email("admin", "a"))
    r = await admin.post(
        "/admin/users", {"email": "New.Coach@Demo.Invalid", "name": "새 코치", "role": "coach"}
    )
    assert r.status_code == 201, r.text
    token = r.json()["token"]

    newcomer = await make_client()
    r = await newcomer.http.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"password": "long-enough-pw"}
    )
    assert r.status_code == 201, r.text
    assert r.json()["me"]["role"] == "coach"
    assert r.json()["me"]["email"] == "new.coach@demo.invalid"
    new_id = r.json()["me"]["id"]
    # 같은 토큰은 다시 쓸 수 없다
    again = await make_client()
    r = await again.http.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"password": "long-enough-pw"}
    )
    assert r.status_code == 404

    # 비활성화하면 기존 세션이 끊기고 로그인도 안 된다
    r = await admin.patch(f"/admin/users/{new_id}", {"status": "disabled"})
    assert r.status_code == 200 and r.json()["status"] == "disabled"
    assert (await newcomer.get("/me")).status_code == 401
    other = await make_client()
    assert (await other.login("new.coach@demo.invalid", "long-enough-pw")).status_code == 401

    with owner_engine.connect() as conn:
        actions = (
            conn.execute(
                text("SELECT action FROM audit_events WHERE org_id = :o ORDER BY at"),
                {"o": demo["a"].org_id},
            )
            .scalars()
            .all()
        )
    assert {"user.invite", "user.join", "user.update"} <= set(actions)


async def test_last_admin_cannot_be_removed(make_client: Any, demo: dict[str, Any]) -> None:
    admin = await make_client(email("admin", "b"))
    me = admin.me["id"]
    r = await admin.patch(f"/admin/users/{me}", {"role": "coach"})
    assert r.status_code == 409 and r.json()["code"] == "last_admin"
    r = await admin.patch(f"/admin/users/{me}", {"status": "disabled"})
    assert r.status_code == 409
