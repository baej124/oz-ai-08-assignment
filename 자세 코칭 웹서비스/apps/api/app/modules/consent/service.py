"""동의 공개 함수(SPEC 5.1 U1, 9.3, 11.3).

필수 동의(서비스 이용, 건강 관련 정보 처리)는 따로 받는다. 둘 다 있어야 측정을 시작할 수 있다.
선택 동의(외부 LLM 전송, 서비스 개선)를 거부해도 핵심 기능은 그대로 쓴다.
"""

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, not_found
from app.modules.audit import service as audit
from app.modules.consent.models import Consent

ConsentType = Literal["service", "health", "external_llm", "improvement"]
REQUIRED: tuple[ConsentType, ...] = ("service", "health")

# 동의 문서의 현재 판. 문구를 바꾸면 판을 올리고 다시 동의를 받는다.
# 실제 문구는 R2 전 법률 검토(SPEC 11.3).
DOCUMENT_VERSIONS: dict[ConsentType, str] = {
    "service": "2026-12-draft",
    "health": "2026-12-draft",
    "external_llm": "2026-12-draft",
    "improvement": "2026-12-draft",
}


async def _active(db: AsyncSession, p: Principal) -> list[Consent]:
    rows = await db.scalars(
        select(Consent).where(Consent.user_id == p.user_id, Consent.revoked_at.is_(None))
    )
    return list(rows.all())


async def has_active(db: AsyncSession, user_id: uuid.UUID, type_: ConsentType) -> bool:
    """지금 유효한 동의가 있는지(리포트 작업자가 외부 전송 전에 다시 확인한다)."""
    found = await db.scalar(
        select(Consent.id).where(
            Consent.user_id == user_id, Consent.type == type_, Consent.revoked_at.is_(None)
        )
    )
    return found is not None


def _item(c: Consent) -> dict[str, Any]:
    return {"type": c.type, "document_version": c.document_version, "granted_at": c.granted_at}


async def list_active(db: AsyncSession, p: Principal) -> list[dict[str, Any]]:
    return [_item(c) for c in await _active(db, p)]


async def grant(
    db: AsyncSession, p: Principal, type_: ConsentType, document_version: str, ip: str
) -> tuple[dict[str, Any], bool]:
    """(동의, 새로 만들었는가). 이미 같은 판에 동의했으면 그대로 돌려준다."""
    current = DOCUMENT_VERSIONS[type_]
    if document_version != current:
        raise AppError(409, "document_version_outdated", current_version=current)
    for c in await _active(db, p):
        if c.type == type_:
            if c.document_version == current:
                return _item(c), False
            c.revoked_at = datetime.now(UTC)  # 예전 판은 끝내고 새 판으로 받는다
    c = Consent(org_id=p.org_id, user_id=p.user_id, type=type_, document_version=current)
    try:
        async with db.begin_nested():
            db.add(c)
            await db.flush()
    except IntegrityError as exc:  # 같은 동의를 동시에 보낸 경우
        raise AppError(409, "consent_conflict") from exc
    await db.refresh(c)
    await audit.record(
        db, p, "consent.grant", target_type="user", target_id=p.user_id, ip=ip, meta={"type": type_}
    )
    return _item(c), True


async def revoke(db: AsyncSession, p: Principal, type_: ConsentType, ip: str) -> None:
    """철회하면 새 측정을 막는다.

    기존 기록의 삭제 여부는 회원이 따로 고른다(SPEC 9.3, P4 내 데이터).
    """
    for c in await _active(db, p):
        if c.type == type_:
            c.revoked_at = datetime.now(UTC)
            await db.flush()
            await audit.record(
                db,
                p,
                "consent.revoke",
                target_type="user",
                target_id=p.user_id,
                ip=ip,
                meta={"type": type_},
            )
            return
    raise not_found()


async def missing_required(db: AsyncSession, p: Principal) -> list[ConsentType]:
    """측정에 필요한데 유효한(현재 판) 동의가 없는 종류"""
    versions: dict[str, str] = {k: v for k, v in DOCUMENT_VERSIONS.items()}
    have = {c.type for c in await _active(db, p) if c.document_version == versions.get(c.type)}
    return [t for t in REQUIRED if t not in have]


async def history(db: AsyncSession, p: Principal) -> list[dict[str, Any]]:
    """철회한 것까지 모든 동의 기록(내려받기용)."""
    rows = await db.scalars(
        select(Consent).where(Consent.user_id == p.user_id).order_by(Consent.granted_at)
    )
    return [{**_item(c), "revoked_at": c.revoked_at} for c in rows.all()]
