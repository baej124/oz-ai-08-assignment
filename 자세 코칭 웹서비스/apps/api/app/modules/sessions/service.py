"""운동 세션·세트·반복 공개 함수(SPEC 5.1, 9.2, 10).

- 사람은 subject_id(가명 ID)로만 가리킨다. 회원 본인의 세션만 다룬다(다르면 404).
- 반복 저장은 `Idempotency-Key`로 한 번만 저장한다.
  같은 키에 같은 내용이면 저장된 응답을 그대로 돌려준다.
- 범위와 순서를 서버에서 다시 확인한다(SPEC 11.4 측정값 조작).
"""

import hashlib
import json
import statistics
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, not_found
from app.core.exercises import ExerciseInfo, load_exercises
from app.modules.consent import service as consent
from app.modules.scoring import service as scoring
from app.modules.sessions.models import ExerciseSession, IdempotencyRecord, Rep, SessionSet

StopReason = Literal["tired", "pain", "other"]
RepResult = Literal["full", "partial", "unmeasured"]


@dataclass(frozen=True)
class RepData:
    seq: int
    result: RepResult
    started_at_ms: int
    duration_ms: int
    peak: float | None
    quality: float | None
    cues: list[str]
    features: dict[str, Any] | None


async def start_session(db: AsyncSession, p: Principal, engine_version: str) -> ExerciseSession:
    missing = await consent.missing_required(db, p)
    if missing:
        raise AppError(403, "consent_required", missing=missing)
    s = ExerciseSession(
        org_id=p.org_id,
        subject_id=p.subject_id,
        status="in_progress",
        engine_version=engine_version,
    )
    db.add(s)
    await db.flush()
    await db.refresh(s)
    return s


async def owned_session(db: AsyncSession, p: Principal, session_id: uuid.UUID) -> ExerciseSession:
    """회원 본인의 세션. 다른 사람·다른 역할·다른 기관이면 존재를 숨기고 404."""
    s = await db.get(ExerciseSession, session_id)
    if s is None or p.role != "member" or s.subject_id != p.subject_id:
        raise not_found()
    return s


async def owned_set(
    db: AsyncSession, p: Principal, set_id: uuid.UUID
) -> tuple[SessionSet, ExerciseSession]:
    st = await db.get(SessionSet, set_id)
    if st is None:
        raise not_found()
    return st, await owned_session(db, p, st.session_id)


def _require_open(s: ExerciseSession) -> None:
    if s.status != "in_progress":
        raise AppError(409, "session_closed", session_status=s.status)


def _exercise(exercise_id: str, version: int) -> ExerciseInfo:
    info = load_exercises().get(exercise_id)
    if info is None:
        raise AppError(422, "unknown_exercise")
    if info.version != version:
        raise AppError(409, "exercise_version_mismatch", current_version=info.version)
    return info


async def add_set(
    db: AsyncSession,
    s: ExerciseSession,
    exercise_id: str,
    exercise_version: int,
    target: float | None,
    calibration: dict[str, Any] | None,
) -> SessionSet:
    _require_open(s)
    info = _exercise(exercise_id, exercise_version)
    if target is not None and not 0 < target <= info.peak_max:
        raise AppError(422, "target_out_of_range")
    st = SessionSet(
        org_id=s.org_id,
        session_id=s.id,
        exercise_id=exercise_id,
        exercise_version=exercise_version,
        target=target,
        calibration_json=calibration,
    )
    db.add(st)
    await db.flush()
    await db.refresh(st)
    return st


def check_reps(info: ExerciseInfo, reps: list[RepData]) -> None:
    """단위별 범위, 안내 id, 순서(seq 증가, 시작 시각이 줄지 않음)."""
    prev_seq = 0
    prev_start = -1
    for r in reps:
        if r.seq <= prev_seq or r.started_at_ms < prev_start:
            raise AppError(422, "reps_out_of_order", seq=r.seq)
        prev_seq, prev_start = r.seq, r.started_at_ms
        if r.result != "unmeasured" and r.peak is None:
            raise AppError(422, "peak_required", seq=r.seq)
        if r.peak is not None and not 0 <= r.peak <= info.peak_max:
            raise AppError(422, "peak_out_of_range", seq=r.seq)
        unknown = [c for c in r.cues if c not in info.cue_ids]
        if unknown:
            raise AppError(422, "unknown_cue", seq=r.seq)


def request_hash(set_id: uuid.UUID, body: dict[str, Any]) -> str:
    raw = json.dumps({"set_id": str(set_id), "body": body}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


async def save_reps(
    db: AsyncSession,
    p: Principal,
    st: SessionSet,
    s: ExerciseSession,
    key: str,
    body_hash: str,
    reps: list[RepData],
) -> tuple[int, dict[str, Any]]:
    """(HTTP 상태, 응답). 같은 키를 처음 받으면 저장하고, 다시 받으면 저장된 응답을 돌려준다."""
    # 같은 키가 동시에 오면 먼저 온 트랜잭션이 끝날 때까지 기다린다(유일 제약).
    claimed = await db.execute(
        insert(IdempotencyRecord)
        .values(
            id=uuid.uuid4(),
            org_id=p.org_id,
            user_id=p.user_id,
            key=key,
            request_hash=body_hash,
            status_code=0,
            response={},
        )
        .on_conflict_do_nothing(index_elements=["user_id", "key"])
        .returning(IdempotencyRecord.id)
    )
    record_id = claimed.scalar_one_or_none()
    if record_id is None:
        prev = await db.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == p.user_id, IdempotencyRecord.key == key
            )
        )
        if prev is None or prev.request_hash != body_hash:
            raise AppError(422, "idempotency_key_reused")
        return prev.status_code, prev.response

    _require_open(s)
    info = _exercise(st.exercise_id, st.exercise_version)
    check_reps(info, reps)
    saved: list[int] = []
    if reps:
        result = await db.execute(
            insert(Rep)
            .values(
                [
                    {
                        "id": uuid.uuid4(),
                        "org_id": p.org_id,
                        "set_id": st.id,
                        "seq": r.seq,
                        "result": r.result,
                        "started_at_ms": r.started_at_ms,
                        "duration_ms": r.duration_ms,
                        "peak": r.peak,
                        "quality": r.quality,
                        "cues": r.cues,
                        "features": r.features,
                    }
                    for r in reps
                ]
            )
            # 다른 키로 같은 반복을 다시 보내도 한 번만 저장된다.
            .on_conflict_do_nothing(index_elements=["set_id", "seq"])
            .returning(Rep.seq, Rep.id)
        )
        new = {int(seq): rid for seq, rid in result.all()}
        saved = sorted(new)
        # 자세 분류 모델의 섀도 점수(SPEC 8.1). 저장만 하고 응답과 화면에는 넣지 않는다.
        with_features = [(new[r.seq], r.features) for r in reps if r.seq in new and r.features]
        if with_features:
            await scoring.save_shadow_scores(db, p.org_id, st.exercise_id, with_features)
    response = {"saved": saved, "duplicates": sorted({r.seq for r in reps} - set(saved))}
    rec = await db.get(IdempotencyRecord, record_id)
    if rec is not None:
        rec.status_code = 200
        rec.response = response
    return 200, response


async def complete(s: ExerciseSession) -> ExerciseSession:
    if s.status == "completed":
        return s
    _require_open(s)
    s.status = "completed"
    s.ended_at = datetime.now(UTC)
    return s


async def stop(s: ExerciseSession, reason: StopReason) -> ExerciseSession:
    if s.status == "stopped" and s.stop_reason == reason:
        return s
    _require_open(s)
    s.status = "stopped"
    s.stop_reason = reason
    s.ended_at = datetime.now(UTC)
    return s


def session_item(s: ExerciseSession) -> dict[str, Any]:
    return {
        "id": s.id,
        "status": s.status,
        "stop_reason": s.stop_reason,
        "started_at": s.started_at,
        "ended_at": s.ended_at,
        "engine_version": s.engine_version,
    }


async def session_detail(
    db: AsyncSession, s: ExerciseSession, *, with_features: bool = False
) -> dict[str, Any]:
    sets = (
        await db.scalars(
            select(SessionSet).where(SessionSet.session_id == s.id).order_by(SessionSet.created_at)
        )
    ).all()
    reps = (
        (
            await db.scalars(
                select(Rep).where(Rep.set_id.in_([x.id for x in sets])).order_by(Rep.seq)
            )
        ).all()
        if sets
        else []
    )
    by_set: dict[uuid.UUID, list[Rep]] = {}
    for r in reps:
        by_set.setdefault(r.set_id, []).append(r)
    return {
        **session_item(s),
        "sets": [
            {
                "id": x.id,
                "exercise_id": x.exercise_id,
                "exercise_version": x.exercise_version,
                "target": x.target,
                "reps": [
                    {
                        "seq": r.seq,
                        "result": r.result,
                        "started_at_ms": r.started_at_ms,
                        "duration_ms": r.duration_ms,
                        "peak": r.peak,
                        "quality": r.quality,
                        "cues": r.cues,
                        **({"features": r.features} if with_features else {}),
                    }
                    for r in by_set.get(x.id, [])
                ],
            }
            for x in sets
        ],
    }


async def recent_for_subject(
    db: AsyncSession, subject_id: uuid.UUID, limit: int = 20
) -> list[dict[str, Any]]:
    """코치 화면용 요약. 반복 결과 개수만 돌려준다."""
    sessions = (
        await db.scalars(
            select(ExerciseSession)
            .where(ExerciseSession.subject_id == subject_id)
            .order_by(ExerciseSession.started_at.desc())
            .limit(limit)
        )
    ).all()
    out = []
    for s in sessions:
        counts = (
            await db.execute(
                select(Rep.result, func.count())
                .join(SessionSet, SessionSet.id == Rep.set_id)
                .where(SessionSet.session_id == s.id)
                .group_by(Rep.result)
            )
        ).all()
        out.append({**session_item(s), "rep_counts": {str(r): int(n) for r, n in counts}})
    return out


async def last_session_at(
    db: AsyncSession, subject_ids: list[uuid.UUID]
) -> dict[uuid.UUID, datetime]:
    if not subject_ids:
        return {}
    rows = (
        await db.execute(
            select(ExerciseSession.subject_id, func.max(ExerciseSession.started_at))
            .where(ExerciseSession.subject_id.in_(subject_ids))
            .group_by(ExerciseSession.subject_id)
        )
    ).all()
    return {r[0]: r[1] for r in rows}


# ── 추이(SPEC 5.1 U9, 7.6) ─────────────────────────────────────

# 최소 감지 변화량. 각도는 SPEC 7.6의 초기 기준 25°. 이동 비율은 근거가 없어 비교하지 않는다.
MDC: dict[str, float | None] = {"deg": 25.0, "ratio": None}
TREND_LIMIT = 100

TrendChange = Literal["up", "down", "similar", "not_comparable"]


def classify_change(prev: dict[str, Any] | None, cur: dict[str, Any]) -> TrendChange:
    """앞 값과 비교한 변화. 오차보다 작은 차이는 "비슷함"(SPEC 5.1 U9, DESIGN 7.5)."""
    mdc = MDC.get(cur["unit"])
    if prev is None or mdc is None or cur["value"] is None or prev["value"] is None:
        return "not_comparable"
    diff = cur["value"] - prev["value"]
    if abs(diff) < mdc:
        return "similar"
    return "up" if diff > 0 else "down"


def _same_versions(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return bool(
        a["engine_version"] == b["engine_version"]
        and a["exercise_version"] == b["exercise_version"]
    )


async def trends(
    db: AsyncSession, p: Principal, exercise_id: str | None = None
) -> list[dict[str, Any]]:
    """세션·운동마다 점 하나. 값은 센 반복(완전+부분)의 최대 이동량 중앙값.

    엔진이나 운동 정의의 판이 바뀐 점에는 `break_before`를 두고, 판이 다른 값과는 비교하지 않는다.
    """
    q = (
        select(SessionSet, ExerciseSession)
        .join(ExerciseSession, ExerciseSession.id == SessionSet.session_id)
        .where(ExerciseSession.subject_id == p.subject_id)
        .order_by(ExerciseSession.started_at, SessionSet.created_at)
    )
    if exercise_id is not None:
        q = q.where(SessionSet.exercise_id == exercise_id)
    rows = (await db.execute(q)).all()
    if not rows:
        return []
    reps = (await db.scalars(select(Rep).where(Rep.set_id.in_([st.id for st, _ in rows])))).all()
    by_set: dict[uuid.UUID, list[Rep]] = {}
    for r in reps:
        by_set.setdefault(r.set_id, []).append(r)

    groups: dict[tuple[uuid.UUID, str], dict[str, Any]] = {}
    for st, sess in rows:
        g = groups.setdefault(
            (sess.id, st.exercise_id),
            {"session": sess, "set": st, "reps": []},
        )
        g["reps"].extend(by_set.get(st.id, []))

    infos = load_exercises()
    points: list[dict[str, Any]] = []
    last_point: dict[str, dict[str, Any]] = {}
    last_valued: dict[str, dict[str, Any]] = {}
    for g in list(groups.values())[-TREND_LIMIT:]:
        sess, st = g["session"], g["set"]
        counted = [r.peak for r in g["reps"] if r.result != "unmeasured" and r.peak is not None]
        info = infos.get(st.exercise_id)
        point: dict[str, Any] = {
            "session_id": sess.id,
            "started_at": sess.started_at,
            "exercise_id": st.exercise_id,
            "exercise_version": st.exercise_version,
            "engine_version": sess.engine_version,
            "unit": info.unit if info else "deg",
            "value": statistics.median(counted) if counted else None,
            "counted": len(counted),
            "full": sum(1 for r in g["reps"] if r.result == "full"),
            "unmeasured": sum(1 for r in g["reps"] if r.result == "unmeasured"),
            "target": st.target,
        }
        prev = last_point.get(st.exercise_id)
        point["break_before"] = prev is not None and not _same_versions(prev, point)
        ref = last_valued.get(st.exercise_id)
        point["change"] = classify_change(
            ref if ref is not None and _same_versions(ref, point) else None, point
        )
        points.append(point)
        last_point[st.exercise_id] = point
        if point["value"] is not None:
            last_valued[st.exercise_id] = point
    return points


# ── 내 데이터(SPEC 5.1 U11, 9.3) ──────────────────────────────


async def export_sessions(db: AsyncSession, p: Principal) -> list[dict[str, Any]]:
    """회원 본인의 모든 세션(반복별 측정값과 8채널 신호 포함)."""
    sessions = (
        await db.scalars(
            select(ExerciseSession)
            .where(ExerciseSession.subject_id == p.subject_id)
            .order_by(ExerciseSession.started_at)
        )
    ).all()
    return [await session_detail(db, s, with_features=True) for s in sessions]


async def delete_records(db: AsyncSession, p: Principal) -> int:
    """회원 본인의 운동 기록을 모두 지운다. 세트·반복·모델 결과·리포트는 함께 지워진다."""
    result = await db.execute(
        delete(ExerciseSession)
        .where(ExerciseSession.subject_id == p.subject_id)
        .returning(ExerciseSession.id)
    )
    return len(result.scalars().all())
