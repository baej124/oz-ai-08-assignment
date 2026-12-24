"""감사 기록 공개 함수. 다른 모듈은 이 파일만 부른다.

기록에는 이름, 이메일, 측정값을 넣지 않는다.
누가(actor_id), 무엇을(action), 누구의 것을(target) 남긴다.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.db import get_sessionmaker, set_context
from app.core.errors import AppError
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import keyed_hash
from app.modules.audit.models import AuditEvent


def _event(
    p: Principal,
    action: str,
    target_type: str | None,
    target_id: uuid.UUID | None,
    ip: str | None,
    meta: dict[str, Any] | None,
) -> AuditEvent:
    return AuditEvent(
        org_id=p.org_id,
        actor_id=p.user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        ip_hash=keyed_hash(ip, "audit-ip") if ip else None,
        meta=meta,
    )


async def record(
    db: AsyncSession,
    p: Principal,
    action: str,
    *,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    ip: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """요청 트랜잭션 안에서 남긴다. 요청이 오류로 끝나면 함께 사라진다(끝까지 처리된 일만 기록)."""
    db.add(_event(p, action, target_type, target_id, ip, meta))
    await db.flush()


async def record_now(
    p: Principal,
    action: str,
    *,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    ip: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """별도 트랜잭션으로 바로 남긴다.

    거절된 접근처럼 요청이 오류로 끝나도 남아야 하는 기록에 쓴다.
    """
    async with get_sessionmaker()() as db, db.begin():
        await set_context(db, p.org_id, p.user_id)
        db.add(_event(p, action, target_type, target_id, ip, meta))


async def list_events(
    db: AsyncSession, cursor: str | None, limit: int
) -> tuple[list[dict[str, Any]], str | None]:
    """최근 것부터. 커서 방식(SPEC 10). 행 수준 보안으로 이 기관 기록만 보인다."""
    q = select(AuditEvent).order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(limit + 1)
    if cursor:
        at_s, id_s = decode_cursor(cursor, 2)
        try:
            at, id_ = datetime.fromisoformat(at_s), uuid.UUID(id_s)
        except ValueError as exc:
            raise AppError(422, "invalid_cursor") from exc
        q = q.where(tuple_(AuditEvent.at, AuditEvent.id) < tuple_(at, id_))
    rows = list((await db.scalars(q)).all())
    more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "id": r.id,
            "actor_id": r.actor_id,
            "action": r.action,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "meta": r.meta,
            "at": r.at,
        }
        for r in rows
    ]
    next_cursor = encode_cursor(rows[-1].at.isoformat(), rows[-1].id) if more and rows else None
    return items, next_cursor
