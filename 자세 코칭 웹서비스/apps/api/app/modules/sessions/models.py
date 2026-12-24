"""운동 세션, 세트, 반복(SPEC 9.2). 사람은 `subject_id`(가명 ID)로만 가리킨다.

영상과 관절 좌표는 받지 않는다. 반복마다 측정값과 8채널 특징만 저장한다(SPEC 9.1).
"""

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, Float, Integer, SmallInteger, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OptTimestamp, OrgId, UuidPk, ref
from app.core.db import Base


class ExerciseSession(Base):
    __tablename__ = "exercise_sessions"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    started_at: Mapped[CreatedAt]
    ended_at: Mapped[OptTimestamp]
    status: Mapped[str] = mapped_column(Text)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    engine_version: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'completed', 'stopped')", name="status_values"),
        CheckConstraint(
            "stop_reason IS NULL OR stop_reason IN ('tired', 'pain', 'other')",
            name="stop_reason_values",
        ),
    )


class SessionSet(Base):
    __tablename__ = "session_sets"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    session_id: Mapped[uuid.UUID] = ref("exercise_sessions")
    exercise_id: Mapped[str] = mapped_column(Text)
    exercise_version: Mapped[int] = mapped_column(Integer)
    target: Mapped[float | None] = mapped_column(Float)
    calibration_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]


class Rep(Base):
    __tablename__ = "reps"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    set_id: Mapped[uuid.UUID] = ref("session_sets", index=False)
    seq: Mapped[int] = mapped_column(SmallInteger)
    result: Mapped[str] = mapped_column(Text)
    started_at_ms: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    peak: Mapped[float | None] = mapped_column(Float)
    quality: Mapped[float | None] = mapped_column(Float)
    cues: Mapped[list[str]] = mapped_column(ARRAY(Text))
    features: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]

    __table_args__ = (
        # 같은 반복을 두 번 보내도 한 번만 저장된다(SPEC 10).
        UniqueConstraint("set_id", "seq"),
        CheckConstraint("result IN ('full', 'partial', 'unmeasured')", name="result_values"),
    )


class IdempotencyRecord(Base):
    """`Idempotency-Key`로 받은 요청과 그 응답. 같은 키로 다시 오면 저장된 응답을 돌려준다."""

    __tablename__ = "idempotency_keys"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    user_id: Mapped[uuid.UUID] = ref("users", index=False)
    key: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int] = mapped_column(SmallInteger)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]

    __table_args__ = (UniqueConstraint("user_id", "key"),)
