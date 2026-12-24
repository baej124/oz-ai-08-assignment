"""회원 화면에 필요한 주소: 운동 구성, 추이, 내려받기, 삭제 요청(SPEC 5.1 U9·U11, 9.3, 10)."""

import csv
import io
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.sessions.service import classify_change

from .conftest import Client, email, new_key
from .test_sessions import rep

PASSWORD = "member-data-pw"  # noqa: S105 (시험 전용 값)


async def new_member(make_client: Any, org: str = "a", consents: bool = True) -> Client:
    """시험마다 새 회원을 초대해 쓴다(삭제 시험이 다른 시험의 계정을 지우지 않게)."""
    admin = await make_client(email("admin", org))
    addr = f"member-{uuid.uuid4().hex[:8]}@demo.invalid"
    r = await admin.post("/admin/users", {"email": addr, "name": "시험 회원", "role": "member"})
    assert r.status_code == 201, r.text
    c: Client = await make_client()
    r = await c.http.post(
        f"/api/v1/auth/invitations/{r.json()['token']}/accept", json={"password": PASSWORD}
    )
    assert r.status_code == 201, r.text
    c.csrf = r.json()["csrf_token"]
    c.me = r.json()["me"]
    if consents:
        for t in ("service", "health"):
            r = await c.post(f"/me/consents/{t}", {"document_version": "2026-12-draft"})
            assert r.status_code in (200, 201), r.text
    return c


async def session_with(
    c: Client, peaks: list[float | None], engine: str = "0.1.0", exercise: str = "squat"
) -> str:
    r = await c.post("/sessions", {"engine_version": engine})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = await c.post(
        f"/sessions/{sid}/sets", {"exercise_id": exercise, "exercise_version": 1, "target": 80}
    )
    set_id = r.json()["id"]
    reps = [
        rep(i + 1, peak=pk) if pk is not None else rep(i + 1, result="unmeasured", peak=None)
        for i, pk in enumerate(peaks)
    ]
    r = await c.post(
        f"/sets/{set_id}/reps:batch", {"reps": reps}, headers={"Idempotency-Key": new_key()}
    )
    assert r.status_code == 200, r.text
    assert (await c.post(f"/sessions/{sid}/complete")).status_code == 200
    return str(sid)


# ── 운동 구성 ──────────────────────────────────────────────


async def test_program_none_then_latest(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    c = await new_member(make_client)
    r = await c.get("/me/program")
    assert r.status_code == 200 and r.json() is None

    coach_id = demo["a"].users["coach"]
    with owner_engine.begin() as conn:
        for version, reps_ in ((1, 8), (2, 12)):
            pid = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO programs (id, org_id, member_id, version, created_by) "
                    "VALUES (:id, :o, :m, :v, :c)"
                ),
                {"id": pid, "o": demo["a"].org_id, "m": c.me["id"], "v": version, "c": coach_id},
            )
            conn.execute(
                text(
                    "INSERT INTO program_items (id, org_id, program_id, exercise_id, sets, reps, "
                    "weekdays) VALUES (:id, :o, :p, 'squat', 2, :r, ARRAY[4,0,2]::smallint[])"
                ),
                {"id": uuid.uuid4(), "o": demo["a"].org_id, "p": pid, "r": reps_},
            )
    body = (await c.get("/me/program")).json()
    assert body["version"] == 2
    assert body["items"] == [{"exercise_id": "squat", "sets": 2, "reps": 12, "weekdays": [0, 2, 4]}]


async def test_member_routes_are_member_only(make_client: Any, demo: dict[str, Any]) -> None:
    coach = await make_client(email("coach", "a"))
    for path in ("/me/program", "/me/trends"):
        assert (await coach.get(path)).status_code == 403
    assert (await coach.post("/me/export")).status_code == 403
    assert (await coach.post("/me/deletion-request", {"scope": "records"})).status_code == 403


# ── 추이 ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("prev", "cur", "unit", "expected"),
    [
        (80.0, 104.9, "deg", "similar"),  # 25° 미만은 비슷함
        (80.0, 105.0, "deg", "up"),
        (80.0, 55.0, "deg", "down"),
        (None, 80.0, "deg", "not_comparable"),
        (80.0, None, "deg", "not_comparable"),
        (0.2, 0.9, "ratio", "not_comparable"),  # 이동 비율은 근거가 없어 비교하지 않는다
    ],
)
def test_classify_change(prev: float | None, cur: float | None, unit: str, expected: str) -> None:
    p = None if prev is None else {"value": prev, "unit": unit}
    assert classify_change(p, {"value": cur, "unit": unit}) == expected


async def test_trends_points_and_changes(make_client: Any, demo: dict[str, Any]) -> None:
    c = await new_member(make_client)
    assert (await c.get("/me/trends")).json()["points"] == []

    s1 = await session_with(c, [70, 80, 90, None])  # 중앙값 80, 측정 못 함 1
    await session_with(c, [85, 90, 95])  # 90: +10 → 비슷함
    await session_with(c, [None, None])  # 센 반복 없음 → 값 없음
    await session_with(c, [115, 120, 125])  # 120: 값 있는 앞 점(90)보다 +30 → 늘었음
    await session_with(c, [60, 60, 60], engine="0.2.0")  # 엔진 판이 바뀜 → 비교 안 함

    body = (await c.get("/me/trends")).json()
    assert body["mdc"] == {"deg": 25.0, "ratio": None}
    pts = body["points"]
    assert [p["value"] for p in pts] == [80, 90, None, 120, 60]
    assert [p["change"] for p in pts] == [
        "not_comparable",
        "similar",
        "not_comparable",
        "up",
        "not_comparable",
    ]
    assert [p["break_before"] for p in pts] == [False, False, False, False, True]
    assert pts[0]["session_id"] == s1
    assert (pts[0]["counted"], pts[0]["full"], pts[0]["unmeasured"]) == (3, 3, 1)
    assert pts[0]["unit"] == "deg"

    only = (await c.get("/me/trends", params={"exercise_id": "side_lunge"})).json()["points"]
    assert only == []


async def test_trends_keep_only_latest_points(
    make_client: Any, demo: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """기록이 쌓여도 최근 TREND_LIMIT개 (세션, 운동)만 읽는다. 창 밖의 점과는 비교하지 않는다."""
    from app.modules.sessions import service

    monkeypatch.setattr(service, "TREND_LIMIT", 3)
    c = await new_member(make_client)
    sids = [await session_with(c, [v]) for v in (10, 20, 30, 40, 90)]
    pts = (await c.get("/me/trends")).json()["points"]
    assert [p["session_id"] for p in pts] == sids[2:]
    assert [p["value"] for p in pts] == [30, 40, 90]
    assert [p["change"] for p in pts] == ["not_comparable", "similar", "up"]
    only = (await c.get("/me/trends", params={"exercise_id": "squat"})).json()["points"]
    assert [p["session_id"] for p in only] == sids[2:]


async def test_trends_show_only_own_sessions(make_client: Any, demo: dict[str, Any]) -> None:
    a = await new_member(make_client)
    b = await new_member(make_client)
    await session_with(a, [80])
    assert (await b.get("/me/trends")).json()["points"] == []


# ── 내려받기 ──────────────────────────────────────────────


async def test_export_json_and_csv(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    c = await new_member(make_client)
    other = await new_member(make_client)
    await session_with(other, [99])
    sid = await session_with(c, [80, None])

    r = await c.post("/me/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert "attachment" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store"
    data = json.loads(r.content)
    assert data["profile"]["email"] == c.me["email"]
    assert {x["type"] for x in data["consents"]} == {"service", "health"}
    assert [s["id"] for s in data["sessions"]] == [sid]
    reps_ = data["sessions"][0]["sets"][0]["reps"]
    assert [x["result"] for x in reps_] == ["full", "unmeasured"]
    assert "features" in reps_[0]

    r = await c.post("/me/export?format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    text_ = r.content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text_)))
    assert [x["result"] for x in rows] == ["full", "unmeasured"]
    assert rows[0]["session_id"] == sid and rows[1]["peak"] == ""
    assert "features" not in rows[0]

    with owner_engine.connect() as conn:
        n = conn.execute(
            text(
                "SELECT count(*) FROM audit_events WHERE actor_id = :u AND action = 'data.export'"
            ),
            {"u": c.me["id"]},
        ).scalar_one()
    assert n == 2


# ── 삭제 요청 ──────────────────────────────────────────────


async def test_delete_records_keeps_account(make_client: Any, demo: dict[str, Any]) -> None:
    c = await new_member(make_client)
    other = await new_member(make_client)
    await session_with(other, [80])
    sid = await session_with(c, [80, 85])

    r = await c.post("/me/deletion-request", {"scope": "records"})
    assert r.status_code == 200 and r.json() == {"scope": "records", "deleted_sessions": 1}
    assert (await c.get(f"/sessions/{sid}")).status_code == 404
    assert (await c.get("/me/trends")).json()["points"] == []
    assert (await c.get("/me")).status_code == 200  # 계정은 그대로
    assert len((await other.get("/me/trends")).json()["points"]) == 1  # 다른 회원 기록은 그대로


async def test_delete_account_blocks_use_immediately(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    c = await new_member(make_client)
    await session_with(c, [80])
    addr = c.me["email"]

    r = await c.post("/me/deletion-request", {"scope": "account"})
    assert r.status_code == 200 and r.json()["deleted_sessions"] == 1
    assert "lbc_session" in r.headers.get("set-cookie", "")
    assert (await c.get("/me")).status_code == 401  # 로그인이 끝났다
    again = await make_client()
    assert (await again.login(addr, PASSWORD)).status_code == 401  # 다시 로그인할 수 없다

    with owner_engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM users WHERE id = :u"), {"u": c.me["id"]}
        ).scalar_one()
        meta = conn.execute(
            text(
                "SELECT meta FROM audit_events WHERE actor_id = :u "
                "AND action = 'data.delete_request'"
            ),
            {"u": c.me["id"]},
        ).scalar_one()
    assert status == "deletion_requested"
    assert meta == {"scope": "account", "sessions": 1}


async def test_deletion_scope_is_validated(make_client: Any, demo: dict[str, Any]) -> None:
    c = await new_member(make_client, consents=False)
    r = await c.post("/me/deletion-request", {"scope": "everything"})
    assert r.status_code == 422
