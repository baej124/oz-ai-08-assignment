"""운동 리포트(SPEC 12장). 세션 하나에 리포트 하나."""

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OrgId, UuidPk, ref
from app.core.db import Base


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    session_id: Mapped[uuid.UUID] = ref("exercise_sessions")
    status: Mapped[str] = mapped_column(Text)
    # llm, template, fixed(통증 중지 고정 문구)
    source: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # 템플릿·고정 문구를 쓴 이유(llm_off, no_consent, timeout, unknown_number …). 회원에게 보이지
    # 않는다.
    fallback_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[CreatedAt]

    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status_values"),
        CheckConstraint(
            "source IS NULL OR source IN ('llm', 'template', 'fixed')", name="source_values"
        ),
        UniqueConstraint("session_id"),
    )
