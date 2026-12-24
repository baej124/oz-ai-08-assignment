"""세션·세트·반복 저장, Idempotency-Key, 범위·순서 검사, 동의 차단(SPEC 9.3, 10, 11.4)."""

import base64
import struct
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .conftest import Client, email, new_key


def rep(seq: int, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "seq": seq,
        "result": "full",
        "started_at_ms": seq * 3000,
        "duration_ms": 2500,
        "peak": 82.5,
        "quality": 0.9,
        "cues": [],
    }
    return {**base, **kw}


async def open_set(c: Client, exercise: str = "squat") -> tuple[str, str]:
    r = await c.post("/sessions", {"engine_version": "0.1.0"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = await c.post(
        f"/sessions/{sid}/sets", {"exercise_id": exercise, "exercise_version": 1, "target": 80}
    )
    assert r.status_code == 201, r.text
    return sid, r.json()["id"]


async def test_full_session_flow(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    sid, set_id = await open_set(c)
    r = await c.post(
        f"/sets/{set_id}/reps:batch",
        {"reps": [rep(1), rep(2, result="partial", peak=55, cues=["depth_short"])]},
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"saved": [1, 2], "duplicates": []}
    r = await c.post(f"/sessions/{sid}/complete")
    assert r.status_code == 200 and r.json()["status"] == "completed"
    detail = (await c.get(f"/sessions/{sid}")).json()
    assert [x["seq"] for x in detail["sets"][0]["reps"]] == [1, 2]
    assert detail["sets"][0]["reps"][1]["cues"] == ["depth_short"]
    # 끝난 세션에는 더 저장할 수 없다
    r = await c.post(
        f"/sets/{set_id}/reps:batch", {"reps": [rep(3)]}, headers={"Idempotency-Key": new_key()}
    )
    assert r.status_code == 409 and r.json()["code"] == "session_closed"


async def test_same_reps_twice_saved_once(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    """같은 반복을 두 번 전송 → 한 번만 저장(PLAN P3 필수 시험)"""
    c = await make_client(email("member1", "a"))
    _, set_id = await open_set(c)
    body = {"reps": [rep(1), rep(2)]}
    key = new_key()
    first = await c.post(f"/sets/{set_id}/reps:batch", body, headers={"Idempotency-Key": key})
    retry = await c.post(f"/sets/{set_id}/reps:batch", body, headers={"Idempotency-Key": key})
    assert first.status_code == retry.status_code == 200
    assert retry.json() == first.json() == {"saved": [1, 2], "duplicates": []}
    # 다른 키로 같은 반복을 보내도 다시 저장되지 않는다
    other = await c.post(
        f"/sets/{set_id}/reps:batch",
        {"reps": [rep(2), rep(3)]},
        headers={"Idempotency-Key": new_key()},
    )
    assert other.json() == {"saved": [3], "duplicates": [2]}
    # 같은 키에 다른 내용은 거절
    reused = await c.post(
        f"/sets/{set_id}/reps:batch", {"reps": [rep(4)]}, headers={"Idempotency-Key": key}
    )
    assert reused.status_code == 422 and reused.json()["code"] == "idempotency_key_reused"
    with owner_engine.connect() as conn:
        n = conn.execute(
            text("SELECT count(*) FROM reps WHERE set_id = :s"), {"s": set_id}
        ).scalar_one()
    assert n == 3


async def test_idempotency_key_required(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    _, set_id = await open_set(c)
    r = await c.post(f"/sets/{set_id}/reps:batch", {"reps": [rep(1)]})
    assert r.status_code == 400 and r.json()["code"] == "idempotency_key_required"


def _features(values: list[float] | None = None) -> dict[str, Any]:
    vals = values if values is not None else [0.5] * 512
    return {
        "schema": "feat-v1",
        "shape": [64, 8],
        "encoding": "f32-base64",
        "data": base64.b64encode(struct.pack(f"<{len(vals)}f", *vals)).decode(),
    }


async def test_rejects_out_of_range_and_out_of_order(
    make_client: Any, demo: dict[str, Any]
) -> None:
    c = await make_client(email("member1", "a"))
    _, set_id = await open_set(c)

    async def send(reps: list[dict[str, Any]]) -> Any:
        return await c.post(
            f"/sets/{set_id}/reps:batch", {"reps": reps}, headers={"Idempotency-Key": new_key()}
        )

    cases = {
        "peak_out_of_range": [rep(1, peak=500)],
        "unknown_cue": [rep(1, cues=["not_a_rule"])],
        "reps_out_of_order": [rep(2), rep(1)],
        "peak_required": [rep(1, peak=None)],
    }
    for code, reps in cases.items():
        r = await send(reps)
        assert r.status_code == 422 and r.json()["code"] == code, (code, r.text)
    assert (await send([rep(1, quality=1.5)])).status_code == 422
    assert (await send([rep(1, features=_features([1.0] * 10))])).status_code == 422
    assert (
        await send([rep(1, features=_features([float("nan")] + [0.0] * 511))])
    ).status_code == 422
    ok = await send([rep(1, result="unmeasured", peak=None), rep(2, features=_features())])
    assert ok.status_code == 200, ok.text


async def test_unknown_exercise_and_version(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    sid = (await c.post("/sessions", {"engine_version": "0.1.0"})).json()["id"]
    r = await c.post(f"/sessions/{sid}/sets", {"exercise_id": "push_up", "exercise_version": 1})
    assert r.status_code == 422 and r.json()["code"] == "unknown_exercise"
    r = await c.post(f"/sessions/{sid}/sets", {"exercise_id": "squat", "exercise_version": 99})
    assert r.status_code == 409 and r.json()["current_version"] == 1


async def test_stop_with_reason(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    sid, _ = await open_set(c)
    r = await c.post(f"/sessions/{sid}/stop", {"reason": "pain"})
    assert r.status_code == 200 and r.json()["stop_reason"] == "pain"
    assert (await c.post(f"/sessions/{sid}/complete")).status_code == 409


async def test_consent_required_and_revoke_blocks(make_client: Any, demo: dict[str, Any]) -> None:
    """동의 철회 후 세션 시작 → 차단(PLAN P3 필수 시험)"""
    m2 = await make_client(email("member2", "a"))
    r = await m2.post("/sessions", {"engine_version": "0.1.0"})
    assert r.status_code == 403 and r.json()["missing"] == ["service", "health"]

    versions = (await m2.get("/me/consents")).json()["versions"]
    for t in ("service", "health"):
        r = await m2.post(f"/me/consents/{t}", {"document_version": versions[t]})
        assert r.status_code == 201
    again = await m2.post("/me/consents/health", {"document_version": versions["health"]})
    assert again.status_code == 200  # 이미 동의함
    assert (await m2.post("/sessions", {"engine_version": "0.1.0"})).status_code == 201

    assert (await m2.delete("/me/consents/health")).status_code == 204
    r = await m2.post("/sessions", {"engine_version": "0.1.0"})
    assert r.status_code == 403 and r.json()["missing"] == ["health"]
    assert (await m2.delete("/me/consents/health")).status_code == 404


async def test_outdated_document_version(make_client: Any, demo: dict[str, Any]) -> None:
    m2 = await make_client(email("member2", "b"))
    r = await m2.post("/me/consents/service", {"document_version": "1999-old"})
    assert r.status_code == 409 and r.json()["code"] == "document_version_outdated"


async def test_exercises_list(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("coach", "a"))
    items = (await c.get("/exercises")).json()
    assert {e["id"] for e in items} == {
        "squat",
        "sit_to_stand",
        "split_lunge",
        "side_lunge",
        "knee_raise",
        "leg_raise",
    }
    assert next(e for e in items if e["id"] == "side_lunge")["unit"] == "ratio"
