"""운동 목록, 세션·세트·반복 저장 경로(SPEC 10)."""

import base64
import binascii
import math
import struct
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentPrincipal, MemberPrincipal
from app.core.db import get_db
from app.core.errors import AppError
from app.core.exercises import load_exercises
from app.modules.sessions import service
from app.modules.sessions.models import ExerciseSession, SessionSet

Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
router = APIRouter(tags=["sessions"])

FEATURE_SHAPE = (64, 8)
FEATURE_BYTES = FEATURE_SHAPE[0] * FEATURE_SHAPE[1] * 4


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExerciseOut(BaseModel):
    id: str
    version: int
    name: str
    view: Literal["side", "front"]
    unit: Literal["deg", "ratio"]
    reviewed: bool
    safety_note: str
    aid: str | None = Field(description="필요한 보조물. 없으면 null")


@router.get("/exercises", response_model=list[ExerciseOut], tags=["exercises"])
async def list_exercises(p: CurrentPrincipal) -> list[ExerciseOut]:
    return [
        ExerciseOut(
            id=e.id,
            version=e.version,
            name=e.name,
            view=e.view,
            unit=e.unit,
            reviewed=e.reviewed,
            safety_note=e.safety_note,
            aid=e.aid,
        )
        for e in load_exercises().values()
    ]


class SessionIn(Strict):
    engine_version: str = Field(min_length=1, max_length=40)


class SessionOut(BaseModel):
    id: uuid.UUID
    status: Literal["in_progress", "completed", "stopped"]
    stop_reason: Literal["tired", "pain", "other"] | None
    started_at: datetime
    ended_at: datetime | None
    engine_version: str


class SetIn(Strict):
    exercise_id: str = Field(min_length=1, max_length=40)
    exercise_version: int = Field(ge=1)
    target: float | None = None
    calibration: dict[str, float | list[float] | str | None] | None = Field(
        default=None, max_length=20
    )


class SetOut(BaseModel):
    id: uuid.UUID
    exercise_id: str
    exercise_version: int
    target: float | None


class Features(Strict):
    """8채널 반복 특징(SPEC 8.2). 관절 좌표 원본이 아니다."""

    schema_: Literal["feat-v1"] = Field(alias="schema")
    shape: tuple[Literal[64], Literal[8]]
    encoding: Literal["f32-base64"]
    data: str = Field(max_length=4096)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @field_validator("data")
    @classmethod
    def _finite_f32(cls, v: str) -> str:
        try:
            raw = base64.b64decode(v, validate=True)
        except binascii.Error as exc:
            raise ValueError("base64가 아닙니다") from exc
        if len(raw) != FEATURE_BYTES:
            raise ValueError("크기가 64×8 float32와 다릅니다")
        if not all(
            math.isfinite(x) and abs(x) <= 1e4
            for x in struct.unpack(f"<{FEATURE_BYTES // 4}f", raw)
        ):
            raise ValueError("값의 범위가 맞지 않습니다")
        return v


class RepIn(Strict):
    seq: int = Field(ge=1, le=1000)
    result: Literal["full", "partial", "unmeasured"]
    started_at_ms: int = Field(ge=0, le=4 * 3600 * 1000)
    duration_ms: int = Field(ge=1, le=600_000)
    peak: float | None = None
    quality: float | None = Field(default=None, ge=0, le=1)
    cues: list[str] = Field(default_factory=list, max_length=10)
    features: Features | None = None


class RepsIn(Strict):
    reps: list[RepIn] = Field(min_length=1, max_length=100)


class RepsOut(BaseModel):
    saved: list[int] = Field(description="이번에 저장된 반복 번호")
    duplicates: list[int] = Field(description="이미 저장되어 있어 건너뛴 반복 번호")


class RepOut(BaseModel):
    seq: int
    result: Literal["full", "partial", "unmeasured"]
    started_at_ms: int
    duration_ms: int
    peak: float | None
    quality: float | None
    cues: list[str]


class SetDetail(SetOut):
    reps: list[RepOut]


class SessionDetail(SessionOut):
    sets: list[SetDetail]


class StopIn(Strict):
    reason: Literal["tired", "pain", "other"]


# 대상 id가 있는 주소: 회원 본인 것이 아니면 본문 검사보다 먼저 404(존재 숨김)
async def _session(p: CurrentPrincipal, session_id: uuid.UUID, db: Db) -> ExerciseSession:
    return await service.owned_session(db, p, session_id)


async def _set(
    p: CurrentPrincipal, set_id: uuid.UUID, db: Db
) -> tuple[SessionSet, ExerciseSession]:
    return await service.owned_set(db, p, set_id)


OwnedSession = Annotated[ExerciseSession, Depends(_session)]
OwnedSet = Annotated[tuple[SessionSet, ExerciseSession], Depends(_set)]


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def start_session(p: MemberPrincipal, body: SessionIn, db: Db) -> SessionOut:
    s = await service.start_session(db, p, body.engine_version)
    return SessionOut.model_validate(service.session_item(s))


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(s: OwnedSession, db: Db) -> SessionDetail:
    return SessionDetail.model_validate(await service.session_detail(db, s))


@router.post(
    "/sessions/{session_id}/sets", response_model=SetOut, status_code=status.HTTP_201_CREATED
)
async def add_set(s: OwnedSession, body: SetIn, db: Db) -> SetOut:
    st = await service.add_set(
        db, s, body.exercise_id, body.exercise_version, body.target, body.calibration
    )
    return SetOut(
        id=st.id, exercise_id=st.exercise_id, exercise_version=st.exercise_version, target=st.target
    )


@router.post("/sets/{set_id}/reps:batch", response_model=RepsOut)
async def save_reps(
    p: CurrentPrincipal,
    owned: OwnedSet,
    body: RepsIn,
    db: Db,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> RepsOut:
    if idempotency_key is None or not 8 <= len(idempotency_key) <= 128:
        raise AppError(400, "idempotency_key_required")
    st, s = owned
    payload = body.model_dump(mode="json", by_alias=True)
    reps = [
        service.RepData(
            seq=r.seq,
            result=r.result,
            started_at_ms=r.started_at_ms,
            duration_ms=r.duration_ms,
            peak=r.peak,
            quality=r.quality,
            cues=r.cues,
            features=r.features.model_dump(by_alias=True) if r.features else None,
        )
        for r in body.reps
    ]
    _, out = await service.save_reps(
        db, p, st, s, idempotency_key, service.request_hash(st.id, payload), reps
    )
    return RepsOut.model_validate(out)


@router.post("/sessions/{session_id}/complete", response_model=SessionOut)
async def complete_session(s: OwnedSession) -> SessionOut:
    return SessionOut.model_validate(service.session_item(await service.complete(s)))


@router.post("/sessions/{session_id}/stop", response_model=SessionOut)
async def stop_session(s: OwnedSession, body: StopIn) -> SessionOut:
    return SessionOut.model_validate(service.session_item(await service.stop(s, body.reason)))


class TrendPoint(BaseModel):
    session_id: uuid.UUID
    started_at: datetime
    exercise_id: str
    exercise_version: int
    engine_version: str
    unit: Literal["deg", "ratio"]
    value: float | None = Field(description="센 반복의 최대 이동량 중앙값. 센 반복이 없으면 null")
    counted: int
    full: int
    unmeasured: int
    target: float | None
    break_before: bool = Field(description="엔진이나 운동 정의의 판이 앞 점과 다름")
    change: Literal["up", "down", "similar", "not_comparable"]


class TrendsOut(BaseModel):
    mdc: dict[str, float | None] = Field(description="단위별 최소 감지 변화량(SPEC 7.6)")
    points: list[TrendPoint]


@router.get("/me/trends", response_model=TrendsOut)
async def my_trends(
    p: MemberPrincipal, db: Db, exercise_id: Annotated[str | None, Query(max_length=40)] = None
) -> TrendsOut:
    points = await service.trends(db, p, exercise_id)
    return TrendsOut(mdc=service.MDC, points=[TrendPoint.model_validate(x) for x in points])
