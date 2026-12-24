"""동의 기록(SPEC 5.1 U1, 11.3). 동의와 철회는 행을 지우지 않고 시각으로 남긴다."""

import uuid

from sqlalchemy import CheckConstraint, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OptTimestamp, OrgId, UuidPk, ref
from app.core.db import Base


class Consent(Base):
    __tablename__ = "consents"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    user_id: Mapped[uuid.UUID] = ref("users", index=False)
    type: Mapped[str] = mapped_column(Text)
    document_version: Mapped[str] = mapped_column(Text)
    granted_at: Mapped[CreatedAt]
    revoked_at: Mapped[OptTimestamp]

    __table_args__ = (
        CheckConstraint(
            "type IN ('service', 'health', 'external_llm', 'improvement')", name="type_values"
        ),
        # 같은 종류의 유효한 동의는 하나만
        Index(
            "uq_consents_active",
            "user_id",
            "type",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )
