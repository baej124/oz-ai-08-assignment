"""다른 기관의 모든 주소 요청 → 전부 404(PLAN P3 필수 시험).

앱의 경로 목록을 직접 읽어 시험을 만든다. 새 주소가 생기면 자동으로 포함되고,
대상 id 매개변수가 아래 표에 없으면 이 시험이 통과하지 않아 표를 채우게 한다.
"""

import re
from typing import Any

import pytest

from app.main import create_app

from .conftest import Client, email, new_key
from .test_sessions import open_set

# 대상 id가 아닌 경로 매개변수
NOT_RESOURCE = {"type"}
# 기관과 상관없이 토큰을 가진 사람이 쓰는 공개 주소(로그인 전)
PUBLIC_TOKEN_ROUTES = {"/api/v1/auth/invitations/{token}/accept"}


def _routes() -> list[tuple[str, str]]:
    """OpenAPI 문서의 모든 경로(공개 목록). 대상 id가 있는 것만 고른다."""
    out: list[tuple[str, str]] = []
    for path, ops in create_app().openapi()["paths"].items():
        if path in PUBLIC_TOKEN_ROUTES:
            continue
        if set(re.findall(r"{(\w+)}", path)) - NOT_RESOURCE:
            out.extend(
                (m.upper(), path)
                for m in sorted(ops)
                if m in {"get", "post", "put", "patch", "delete"}
            )
    return out


ROUTES = _routes()


def test_route_list_is_not_empty() -> None:
    assert len(ROUTES) >= 8


@pytest.fixture
async def org_b_ids(make_client: Any, demo: dict[str, Any]) -> dict[str, str]:
    """B기관의 실제 대상들. 회원 1이 세션·세트를 만들고, 관리자가 배정 id를 알려 준다."""
    member = await make_client(email("member1", "b"))
    session_id, set_id = await open_set(member)
    r = await member.post(
        f"/sets/{set_id}/reps:batch",
        {
            "reps": [
                {"seq": 1, "result": "full", "started_at_ms": 0, "duration_ms": 2000, "peak": 80}
            ]
        },
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 200
    admin = await make_client(email("admin", "b"))
    assignment_id = (await admin.get("/admin/assignments")).json()[0]["id"]
    b = demo["b"]
    return {
        "session_id": session_id,
        "set_id": set_id,
        "member_id": str(b.users["member1"]),
        "user_id": str(b.users["member1"]),
        "assignment_id": assignment_id,
    }


@pytest.mark.parametrize("role", ["member1", "coach", "admin"])
async def test_every_resource_route_of_other_org_is_404(
    make_client: Any, org_b_ids: dict[str, str], role: str
) -> None:
    c: Client = await make_client(email(role, "a"))
    failures = []
    for method, path in ROUTES:
        params = set(re.findall(r"{(\w+)}", path)) - NOT_RESOURCE
        missing = params - org_b_ids.keys()
        assert not missing, f"{path}: 시험 표에 {missing} 대상을 추가하세요"
        url = path.removeprefix("/api/v1")
        for name, value in org_b_ids.items():
            url = url.replace("{" + name + "}", value)
        url = url.replace("{type}", "service")
        # 본문은 비워 보낸다. 대상 확인이 본문 검사보다 먼저여야 한다.
        r = await c.request(method, url, json={}, headers={"Idempotency-Key": new_key()})
        if r.status_code != 404:
            failures.append(f"{method} {path} → {r.status_code}")
    assert failures == []


async def test_lists_show_only_own_org(
    make_client: Any, org_b_ids: dict[str, str], demo: dict[str, Any]
) -> None:
    b_users = {str(u) for u in demo["b"].users.values()}
    coach = await make_client(email("coach", "a"))
    assert not {m["id"] for m in (await coach.get("/coach/members")).json()} & b_users
    admin = await make_client(email("admin", "a"))
    assert not {u["id"] for u in (await admin.get("/admin/users")).json()["items"]} & b_users
    assert org_b_ids["assignment_id"] not in {
        a["id"] for a in (await admin.get("/admin/assignments")).json()
    }
    events = (await admin.get("/admin/audit-events?limit=100")).json()["items"]
    assert not {e["actor_id"] for e in events} & b_users
