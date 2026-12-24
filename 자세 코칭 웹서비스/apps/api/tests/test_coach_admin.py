"""역할별 권한(SPEC 11.1): 담당 코치만 회원 기록, 관리자는 개인 기록 불가, 조회는 감사 기록."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .conftest import email
from .test_sessions import open_set


def _audit(owner_engine: Engine, action: str, target: Any) -> int:
    with owner_engine.connect() as c:
        return int(
            c.execute(
                text("SELECT count(*) FROM audit_events WHERE action = :a AND target_id = :t"),
                {"a": action, "t": target},
            ).scalar_one()
        )


async def test_assigned_coach_sees_member_and_is_audited(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    member = await make_client(email("member1", "a"))
    await open_set(member)
    coach = await make_client(email("coach", "a"))
    members = (await coach.get("/coach/members")).json()
    target = str(demo["a"].users["member1"])
    assert [m["id"] for m in members] == [target]
    assert members[0]["last_session_at"] is not None
    before = _audit(owner_engine, "member.view", target)
    r = await coach.get(f"/coach/members/{target}")
    assert r.status_code == 200
    assert r.json()["sessions"][0]["status"] == "in_progress"
    assert _audit(owner_engine, "member.view", target) == before + 1


async def test_unassigned_member_is_404_and_audited(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    """담당이 아닌 회원 조회 → 404, 감사 기록 남음(PLAN P3 필수 시험)"""
    coach = await make_client(email("coach", "a"))
    target = demo["a"].users["member2"]
    before = _audit(owner_engine, "member.view_denied", target)
    r = await coach.get(f"/coach/members/{target}")
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert _audit(owner_engine, "member.view_denied", target) == before + 1


async def test_admin_cannot_read_personal_records(make_client: Any, demo: dict[str, Any]) -> None:
    """관리자의 개인 운동 기록 요청 → 차단(PLAN P3 필수 시험)"""
    member = await make_client(email("member1", "a"))
    session_id, _ = await open_set(member)
    admin = await make_client(email("admin", "a"))
    assert (await admin.get(f"/sessions/{session_id}")).status_code == 404
    assert (await admin.get(f"/coach/members/{demo['a'].users['member1']}")).status_code == 404
    assert (await admin.get("/coach/members")).status_code == 403
    assert (await admin.post("/sessions", {"engine_version": "x"})).status_code == 403


async def test_member_cannot_use_coach_or_admin_routes(
    make_client: Any, demo: dict[str, Any]
) -> None:
    member = await make_client(email("member1", "a"))
    assert (await member.get("/coach/members")).status_code == 403
    assert (await member.get("/admin/users")).status_code == 403
    other = await make_client(email("member2", "a"))
    session_id, _ = await open_set(member)
    assert (await other.get(f"/sessions/{session_id}")).status_code == 404


async def test_assignments_and_settings(make_client: Any, demo: dict[str, Any]) -> None:
    admin = await make_client(email("admin", "a"))
    a = demo["a"].users
    r = await admin.post(
        "/admin/assignments", {"coach_id": str(a["coach"]), "member_id": str(a["member2"])}
    )
    assert r.status_code == 201
    dup = await admin.post(
        "/admin/assignments", {"coach_id": str(a["coach"]), "member_id": str(a["member2"])}
    )
    assert dup.status_code == 409
    wrong = await admin.post(
        "/admin/assignments", {"coach_id": str(a["member1"]), "member_id": str(a["member2"])}
    )
    assert wrong.status_code == 422 and wrong.json()["code"] == "role_mismatch"
    ended = await admin.patch(f"/admin/assignments/{r.json()['id']}", {"ended": True})
    assert ended.status_code == 200 and ended.json()["ended_at"] is not None

    s = await admin.patch("/admin/settings", {"retention_days": 180, "external_llm_enabled": True})
    assert s.status_code == 200 and s.json()["retention_days"] == 180
    assert (await admin.patch("/admin/settings", {"retention_days": 5})).status_code == 422
    page = (await admin.get("/admin/audit-events?limit=2")).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    nxt = (await admin.get(f"/admin/audit-events?limit=2&cursor={page['next_cursor']}")).json()
    assert {e["id"] for e in nxt["items"]}.isdisjoint({e["id"] for e in page["items"]})
    assert (await admin.get("/admin/audit-events?cursor=not-a-cursor")).status_code == 422
