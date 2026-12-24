"""운동 리포트(SPEC 12장). 생성 작업은 P7에서 만든다."""

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, Text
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
    # llm, template
    source: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]

    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status_values"),
    )
