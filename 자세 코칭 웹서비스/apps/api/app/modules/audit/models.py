"""감사 기록(SPEC 5.3 A3, 9.2). 애플리케이션 계정은 추가와 조회만 할 수 있다."""

import uuid
from typing import Any

from sqlalchemy import Index, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OrgId, UuidPk
from app.core.db import Base


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    # 사용자를 지워도 기록은 남도록 외래 키를 두지 않는다.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ip_hash: Mapped[str | None] = mapped_column(Text)
    # 이름·이메일·측정값을 넣지 않는다. 역할 변경 전후 같은 짧은 값만
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    at: Mapped[CreatedAt]

    __table_args__ = (Index("ix_audit_events_org_at", "org_id", "at"),)
