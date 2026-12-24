"""코치 화면 서버(SPEC 5.2 C1~C5): 운동 구성·변경 이력·메모, 확인 필요, 회원 상세, 감사 기록."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.sessions import service as sessions

from .conftest import Client, email, new_key
from .test_sessions import _features, open_set, rep

ALL_DAYS = [0, 1, 2, 3, 4, 5, 6]


def _audit_rows(owner_engine: Engine, action: str, target: Any) -> list[Any]:
    with owner_engine.connect() as c:
        return list(
            c.execute(
                text(
                    "SELECT actor_id, meta FROM audit_events "
                    "WHERE action = :a AND target_id = :t ORDER BY at"
                ),
                {"a": action, "t": target},
            ).all()
        )


def _program(note: str | None = None, **item: Any) -> dict[str, Any]:
    base = {"exercise_id": "squat", "sets": 2, "reps": 8, "weekdays": ALL_DAYS}
    return {"items": [{**base, **item}], "note": note}


async def test_coach_saves_program_versions_and_member_sees_latest(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    coach: Client = await make_client(email("coach", "a"))
    member_id = str(demo["a"].users["member1"])
    before = len(_audit_rows(owner_engine, "program.update", member_id))

    r1 = await coach.put(f"/coach/members/{member_id}/program", _program("천천히 해 보세요"))
    assert r1.status_code == 200, r1.text
    body = {
        "items": [
            {"exercise_id": "sit_to_stand", "sets": 1, "reps": 5, "weekdays": [2, 0]},
            {"exercise_id": "squat", "sets": 3, "reps": 12, "weekdays": ALL_DAYS},
        ],
        "note": "  무릎이 불편하면 쉬어 가세요  ",
    }
    r2 = await coach.put(f"/coach/members/{member_id}/program", body)
    assert r2.status_code == 200, r2.text
    v2 = r2.json()
    assert v2["version"] == r1.json()["version"] + 1
    assert v2["note"] == "무릎이 불편하면 쉬어 가세요"
    assert v2["created_by_name"] == "시연 코치 A"
    # 표시 순서는 운동 정의 목록 순서, 요일은 정렬
    assert [i["exercise_id"] for i in v2["items"]] == ["sit_to_stand", "squat"]
    assert v2["items"][0]["weekdays"] == [0, 2]

    page = (await coach.get(f"/coach/members/{member_id}/program")).json()
    assert page["member_name"] == "시연 회원 1 A"
    assert page["current"]["version"] == v2["version"]
    assert [h["version"] for h in page["history"]][:2] == [v2["version"], v2["version"] - 1]

    member: Client = await make_client(email("member1", "a"))
    mine = (await member.get("/me/program")).json()
    assert mine["version"] == v2["version"] and mine["note"] == v2["note"]
    assert "created_by" not in mine

    rows = _audit_rows(owner_engine, "program.update", member_id)
    assert len(rows) == before + 2
    assert str(rows[-1].actor_id) == str(demo["a"].users["coach"])
    assert rows[-1].meta == {"version": v2["version"], "items": 2}
    assert _audit_rows(owner_engine, "program.view", member_id)


async def test_program_input_is_checked(make_client: Any, demo: dict[str, Any]) -> None:
    coach: Client = await make_client(email("coach", "a"))
    url = f"/coach/members/{demo['a'].users['member1']}/program"
    r = await coach.put(url, _program("재활 운동입니다. 정상 범위로 해요"))
    assert r.status_code == 422 and r.json()["code"] == "forbidden_terms"
    assert r.json()["terms"] == ["재활", "정상"]
    assert (await coach.put(url, _program("가" * 201))).json()["code"] == "note_too_long"
    assert (await coach.put(url, _program(exercise_id="push_up"))).json()["code"] == (
        "unknown_exercise"
    )
    assert (await coach.put(url, _program(weekdays=[1, 1]))).json()["code"] == "invalid_weekdays"
    two = {"items": [_program()["items"][0]] * 2}
    assert (await coach.put(url, two)).json()["code"] == "duplicate_exercise"
    bad_bodies: list[dict[str, Any]] = [_program(sets=11), _program(weekdays=[7]), {"items": []}]
    for bad in bad_bodies:
        assert (await coach.put(url, bad)).status_code == 422
    # 빈 메모는 저장하지 않는다
    ok = await coach.put(url, _program("   "))
    assert ok.status_code == 200 and ok.json()["note"] is None


async def test_unassigned_or_admin_cannot_change_program(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    target = str(demo["a"].users["member2"])  # 코치에게 배정되지 않은 회원
    coach: Client = await make_client(email("coach", "a"))
    admin: Client = await make_client(email("admin", "a"))
    before = len(_audit_rows(owner_engine, "program.update_denied", target))
    for c in (coach, admin):
        r = await c.put(f"/coach/members/{target}/program", _program())
        assert r.status_code == 404
        assert (await c.get(f"/coach/members/{target}/program")).status_code == 404
    assert len(_audit_rows(owner_engine, "program.update_denied", target)) == before + 2
    with owner_engine.connect() as conn:
        n = conn.execute(
            text("SELECT count(*) FROM programs WHERE member_id = :m"), {"m": target}
        ).scalar_one()
    assert n == 0


async def test_member_list_flags_pain_stop_and_counts_week(
    make_client: Any, demo: dict[str, Any]
) -> None:
    member: Client = await make_client(email("member1", "a"))
    sid, set_id = await open_set(member)
    r = await member.post(
        f"/sets/{set_id}/reps:batch",
        {"reps": [rep(1, cues=["trunk_lean"]), rep(2, cues=["trunk_lean"])]},
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 200
    assert (await member.post(f"/sessions/{sid}/stop", {"reason": "pain"})).status_code == 200
    coach: Client = await make_client(email("coach", "a"))
    await coach.put(f"/coach/members/{demo['a'].users['member1']}/program", _program())
    rows = (await coach.get("/coach/members")).json()
    row = next(m for m in rows if m["id"] == str(demo["a"].users["member1"]))
    assert {"kind": "pain_stop"} in [{"kind": a["kind"]} for a in row["attention"]]
    assert row["week_done"] >= 1
    today = sessions.local_date(datetime.now(UTC)).weekday()
    assert row["week_planned"] == today + 1  # 매일 하는 구성
    assert row["quality"] in {"good", "fair", "low"}
    assert row["top_cue"]["exercise_id"] == "squat"


async def test_member_without_records_for_7_days_needs_attention(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    admin: Client = await make_client(email("admin", "a"))
    member2 = str(demo["a"].users["member2"])
    r = await admin.post(
        "/admin/assignments", {"coach_id": str(demo["a"].users["coach"]), "member_id": member2}
    )
    assert r.status_code == 201, r.text
    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE coach_assignments SET started_at = :t WHERE id = :i"),
                {"t": datetime.now(UTC) - timedelta(days=9), "i": r.json()["id"]},
            )
        coach: Client = await make_client(email("coach", "a"))
        row = next(m for m in (await coach.get("/coach/members")).json() if m["id"] == member2)
        assert row["last_session_at"] is None and row["quality"] is None
        assert row["attention"] == [{"kind": "inactive", "at": None, "days": 9}]
        assert row["week_planned"] == 0
    finally:
        await admin.patch(f"/admin/assignments/{r.json()['id']}", {"ended": True})


async def test_member_detail_has_sessions_trends_and_shadow_section(
    make_client: Any, demo: dict[str, Any]
) -> None:
    member: Client = await make_client(email("member1", "a"))
    sid, set_id = await open_set(member)
    await member.post(
        f"/sets/{set_id}/reps:batch",
        {"reps": [rep(1, features=_features()), rep(2, result="unmeasured", peak=None)]},
        headers={"Idempotency-Key": new_key()},
    )
    await member.post(f"/sessions/{sid}/complete")
    coach: Client = await make_client(email("coach", "a"))
    d = (await coach.get(f"/coach/members/{demo['a'].users['member1']}")).json()
    s = next(x for x in d["sessions"] if x["id"] == sid)
    assert s["exercises"] == ["squat"] and s["rep_counts"] == {"full": 1, "unmeasured": 1}
    assert s["quality"] == "low"  # 측정 못 함이 50%
    assert s["shadow"]["scored_reps"] == 1
    assert s["shadow"]["model_versions"][0].startswith("pose-v1-squat-")
    assert "rep_ids" not in s
    assert any(t["session_id"] == sid for t in d["trends"])
    assert d["assigned_at"]


async def test_audit_events_show_names(make_client: Any, demo: dict[str, Any]) -> None:
    coach: Client = await make_client(email("coach", "a"))
    member_id = str(demo["a"].users["member1"])
    await coach.get(f"/coach/members/{member_id}")
    admin: Client = await make_client(email("admin", "a"))
    items = (await admin.get("/admin/audit-events", params={"limit": 20})).json()["items"]
    view = next(i for i in items if i["action"] == "member.view" and i["target_id"] == member_id)
    assert view["actor_name"] == "시연 코치 A" and view["target_name"] == "시연 회원 1 A"


def test_quality_rule_matches_screen() -> None:
    assert sessions.quality_of([]) is None
    assert sessions.quality_of([("full", 0.9), ("partial", 0.85)]) == "good"
    assert sessions.quality_of([("full", 0.7)] * 9 + [("unmeasured", None)]) == "fair"
    assert sessions.quality_of([("full", 0.5)]) == "low"
    assert sessions.quality_of([("full", None)]) == "low"
