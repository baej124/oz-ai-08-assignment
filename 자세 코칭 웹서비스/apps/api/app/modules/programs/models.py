"""운동 구성과 변경 이력(SPEC 5.2 C3). 바꿀 때마다 새 version을 만들고 이전 것은 지우지 않는다.

코치 메모(C4)는 판마다 하나씩 `note`에 둔다(마이그레이션 0002).
"""

import uuid

from sqlalchemy import CheckConstraint, Integer, SmallInteger, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OrgId, UuidPk, ref
from app.core.db import Base


class Program(Base):
    __tablename__ = "programs"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    member_id: Mapped[uuid.UUID] = ref("users", index=False)
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = ref("users")
    # 회원에게 보이는 짧은 코치 메모(SPEC 5.2 C4). 금지 표현은 저장 전에 거른다.
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[CreatedAt]

    __table_args__ = (
        UniqueConstraint("member_id", "version"),
        CheckConstraint("char_length(note) <= 200", name="note_length"),
    )


class ProgramItem(Base):
    __tablename__ = "program_items"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    program_id: Mapped[uuid.UUID] = ref("programs")
    exercise_id: Mapped[str] = mapped_column(Text)
    sets: Mapped[int] = mapped_column(SmallInteger)
    reps: Mapped[int] = mapped_column(SmallInteger)
    # 0=월 … 6=일
    weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))

    __table_args__ = (
        CheckConstraint("sets BETWEEN 1 AND 10", name="sets_range"),
        CheckConstraint("reps BETWEEN 1 AND 50", name="reps_range"),
    )
