"""여러 테이블이 함께 쓰는 열 정의."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import MappedColumn, mapped_column

# 추측할 수 없는 UUID(SPEC 9.2)
UuidPk = Annotated[
    uuid.UUID, mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
]
# 행 수준 보안의 기준 열. 모든 업무 테이블에 둔다.
OrgId = Annotated[
    uuid.UUID,
    mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    ),
]
CreatedAt = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]
Timestamp = Annotated[datetime, mapped_column(DateTime(timezone=True))]
OptTimestamp = Annotated[datetime | None, mapped_column(DateTime(timezone=True))]


def ref(table: str, *, nullable: bool = False, index: bool = True) -> MappedColumn[Any]:
    """다른 테이블의 id를 가리키는 UUID 열"""
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{table}.id", ondelete="CASCADE"),
        nullable=nullable,
        index=index,
    )
