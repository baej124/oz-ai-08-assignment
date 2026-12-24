"""반복별 자세 분류 점수(SPEC 8장). 계산은 scoring.service가 한다."""

import uuid

from sqlalchemy import Boolean, Float, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OrgId, UuidPk, ref
from app.core.db import Base


class ModelScore(Base):
    __tablename__ = "model_scores"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    rep_id: Mapped[uuid.UUID] = ref("reps")
    model_version: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float)
    # 섀도 모드: 저장만 하고 화면에 쓰지 않는다
    shadow: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[CreatedAt]
