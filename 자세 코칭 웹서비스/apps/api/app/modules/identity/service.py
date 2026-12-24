"""계정·로그인·배정·기관 설정 공개 함수. 다른 모듈은 이 파일만 부른다."""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from redis.asyncio import Redis
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.auth import Principal, Role
from app.core.config import get_settings
from app.core.db import set_context
from app.core.errors import AppError, not_found
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import hash_password, new_token, normalize_email, token_hash, verify_password
from app.modules.audit import service as audit
from app.modules.consent import service as consent
from app.modules.identity.models import (
    AuthSession,
    CoachAssignment,
    Invitation,
    Membership,
    Organization,
    User,
)
from app.modules.sessions import service as sessions

INVITATION_DAYS = 7


@dataclass(frozen=True)
class LoginResult:
    principal: Principal
    session_token: str
    csrf_token: str


async def _start_session(
    db: AsyncSession, user_id: uuid.UUID, org_id: uuid.UUID, role: Role, subject_id: uuid.UUID
) -> LoginResult:
    await set_context(db, org_id, user_id)
    session_token, csrf_token = new_token(), new_token()
    session = AuthSession(
        id=uuid.uuid4(),
        org_id=org_id,
        user_id=user_id,
        token_hash=token_hash(session_token),
        csrf_hash=token_hash(csrf_token),
        expires_at=datetime.now(UTC) + timedelta(hours=get_settings().session_hours),
    )
    db.add(session)
    await db.flush()
    return LoginResult(
        Principal(user_id, org_id, role, subject_id, session.id), session_token, csrf_token
    )


async def login(db: AsyncSession, redis: Redis, email: str, password: str, ip: str) -> LoginResult:
    email = normalize_email(email)
    wait = await ratelimit.retry_after(redis, email, ip)
    if wait is not None:
        raise AppError(429, "too_many_attempts", retry_after_s=wait)
    row = (
        await db.execute(
            text(
                "SELECT user_id, password_hash, status, org_id, role, subject_id "
                "FROM auth_find_login(:e)"
            ),
            {"e": email},
        )
    ).one_or_none()
    # 없는 계정도 비밀번호 비교를 거쳐 응답 시간을 맞춘다. 로그인이 안 된 이유는 구분하지 않는다.
    # argon2는 CPU를 오래 쓴다. 이벤트 루프를 막지 않도록 스레드에서 돈다(P8 부하 시험).
    ok = await asyncio.to_thread(verify_password, row.password_hash if row else None, password)
    if not ok or row is None or row.status != "active":
        await ratelimit.record_failure(redis, email, ip)
        raise AppError(401, "invalid_credentials")
    await ratelimit.clear_failures(redis, email)
    return await _start_session(db, row.user_id, row.org_id, row.role, row.subject_id)


async def logout(db: AsyncSession, p: Principal) -> None:
    await db.execute(
        update(AuthSession).where(AuthSession.id == p.session_id).values(revoked_at=func.now())
    )


async def accept_invitation(
    db: AsyncSession, token: str, name: str | None, password: str
) -> LoginResult:
    inv = (
        await db.execute(
            text("SELECT invitation_id, org_id, email, name, role FROM auth_find_invitation(:h)"),
            {"h": token_hash(token)},
        )
    ).one_or_none()
    if inv is None:
        raise not_found()
    user_id = uuid.uuid4()
    password_hash = await asyncio.to_thread(hash_password, password)
    await set_context(db, inv.org_id, user_id)
    try:
        async with db.begin_nested():
            db.add(
                User(
                    id=user_id,
                    email=inv.email,
                    name=(name or inv.name).strip(),
                    password_hash=password_hash,
                )
            )
            await db.flush()
    except IntegrityError as exc:
        # R1은 한 사람이 한 기관에만 속한다(ADR 0003).
        raise AppError(409, "email_taken") from exc
    subject_id = uuid.uuid4()
    db.add(Membership(org_id=inv.org_id, user_id=user_id, role=inv.role, subject_id=subject_id))
    await db.execute(
        update(Invitation).where(Invitation.id == inv.invitation_id).values(accepted_at=func.now())
    )
    result = await _start_session(db, user_id, inv.org_id, inv.role, subject_id)
    await audit.record(db, result.principal, "user.join", target_type="user", target_id=user_id)
    return result


async def me(db: AsyncSession, p: Principal) -> dict[str, Any]:
    user = await db.get(User, p.user_id)
    org = await db.get(Organization, p.org_id)
    if user is None or org is None:
        raise AppError(401, "not_authenticated")
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": p.role,
        "org": {"id": org.id, "name": org.name},
    }


# ── 내 데이터(SPEC 5.1 U11, 9.3) ──────────────────────────────

DeletionScope = Literal["records", "account"]


async def export_my_data(db: AsyncSession, p: Principal, ip: str, fmt: str) -> dict[str, Any]:
    """회원 본인의 정보, 동의 기록, 운동 기록. 내려받은 사실을 감사 기록에 남긴다."""
    data = {
        "exported_at": datetime.now(UTC),
        "profile": await me(db, p),
        "consents": await consent.history(db, p),
        "sessions": await sessions.export_sessions(db, p),
    }
    await audit.record(
        db, p, "data.export", target_type="user", target_id=p.user_id, ip=ip, meta={"format": fmt}
    )
    return data


async def request_deletion(
    db: AsyncSession, p: Principal, scope: DeletionScope, ip: str
) -> dict[str, Any]:
    """records: 운동 기록을 바로 지운다.
    account: 운동 기록을 지우고, 계정을 바로 쓸 수 없게 하고, 모든 로그인을 끝낸다.
    이름·이메일은 관리 절차에서 지운다(R1에는 자동 삭제 작업이 없다. ADR 0004).
    """
    deleted = await sessions.delete_records(db, p)
    if scope == "account":
        user = await db.get(User, p.user_id)
        if user is None:
            raise AppError(401, "not_authenticated")
        user.status = "deletion_requested"
        await db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == p.user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
    await audit.record(
        db,
        p,
        "data.delete_request",
        target_type="user",
        target_id=p.user_id,
        ip=ip,
        meta={"scope": scope, "sessions": deleted},
    )
    return {"scope": scope, "deleted_sessions": deleted}


# ── 관리자 ──────────────────────────────────────────────


def _user_item(u: User, m: Membership) -> dict[str, Any]:
    return {"id": u.id, "name": u.name, "email": u.email, "role": m.role, "status": u.status}


async def list_users(
    db: AsyncSession, cursor: str | None, limit: int
) -> tuple[list[dict[str, Any]], str | None]:
    q = (
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .order_by(User.id)
        .limit(limit + 1)
    )
    if cursor:
        (after,) = decode_cursor(cursor, 1)
        try:
            q = q.where(User.id > uuid.UUID(after))
        except ValueError as exc:
            raise AppError(422, "invalid_cursor") from exc
    rows = (await db.execute(q)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return [_user_item(u, m) for u, m in rows], (encode_cursor(rows[-1][0].id) if more else None)


async def invite(
    db: AsyncSession, p: Principal, email: str, name: str, role: Role, ip: str
) -> dict[str, Any]:
    email = normalize_email(email)
    exists = await db.scalar(select(func.count()).select_from(User).where(User.email == email))
    if exists:
        raise AppError(409, "already_member")
    token = new_token()
    inv = Invitation(
        org_id=p.org_id,
        email=email,
        name=name.strip(),
        role=role,
        token_hash=token_hash(token),
        invited_by=p.user_id,
        expires_at=datetime.now(UTC) + timedelta(days=INVITATION_DAYS),
    )
    db.add(inv)
    await db.flush()
    await audit.record(
        db, p, "user.invite", target_type="invitation", target_id=inv.id, ip=ip, meta={"role": role}
    )
    # 토큰 원문은 이 응답에서 한 번만 보여 준다. 로그에는 남기지 않는다.
    return {"id": inv.id, "token": token, "expires_at": inv.expires_at, "role": role}


async def _membership(db: AsyncSession, user_id: uuid.UUID) -> tuple[User, Membership] | None:
    row = (
        await db.execute(
            select(User, Membership)
            .join(Membership, Membership.user_id == User.id)
            .where(User.id == user_id)
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


async def require_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    """이 기관의 사용자가 아니면 404(행 수준 보안으로 다른 기관 사용자는 보이지 않는다)."""
    if await _membership(db, user_id) is None:
        raise not_found()


async def require_assignment(db: AsyncSession, assignment_id: uuid.UUID) -> None:
    if await db.get(CoachAssignment, assignment_id) is None:
        raise not_found()


async def _active_admins(db: AsyncSession) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(Membership)
            .join(User, User.id == Membership.user_id)
            .where(Membership.role == "admin", User.status == "active")
        )
        or 0
    )


async def update_user(
    db: AsyncSession,
    p: Principal,
    user_id: uuid.UUID,
    role: Role | None,
    status: str | None,
    ip: str,
) -> dict[str, Any]:
    found = await _membership(db, user_id)
    if found is None:
        raise not_found()
    user, m = found
    removes_admin = (
        m.role == "admin"
        and user.status == "active"
        and ((role is not None and role != "admin") or (status is not None and status != "active"))
    )
    if removes_admin and await _active_admins(db) <= 1:
        raise AppError(409, "last_admin")
    meta: dict[str, Any] = {}
    if role is not None and role != m.role:
        meta["role"] = {"from": m.role, "to": role}
        m.role = role
    if status is not None and status != user.status:
        meta["status"] = {"from": user.status, "to": status}
        user.status = status
        if status != "active":
            # 비활성화하면 로그인 세션을 모두 끊는다(SPEC 11.4).
            await db.execute(
                update(AuthSession)
                .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
                .values(revoked_at=func.now())
            )
    await db.flush()
    if meta:
        await audit.record(
            db, p, "user.update", target_type="user", target_id=user.id, ip=ip, meta=meta
        )
    return _user_item(user, m)


def _assignment_item(a: CoachAssignment) -> dict[str, Any]:
    return {
        "id": a.id,
        "coach_id": a.coach_id,
        "member_id": a.member_id,
        "started_at": a.started_at,
        "ended_at": a.ended_at,
    }


async def list_assignments(db: AsyncSession, active_only: bool) -> list[dict[str, Any]]:
    q = select(CoachAssignment).order_by(CoachAssignment.started_at.desc())
    if active_only:
        q = q.where(CoachAssignment.ended_at.is_(None))
    return [_assignment_item(a) for a in (await db.scalars(q)).all()]


async def create_assignment(
    db: AsyncSession, p: Principal, coach_id: uuid.UUID, member_id: uuid.UUID, ip: str
) -> dict[str, Any]:
    coach = await _membership(db, coach_id)
    member = await _membership(db, member_id)
    if coach is None or member is None:
        raise not_found()
    if coach[1].role != "coach" or member[1].role != "member":
        raise AppError(422, "role_mismatch")
    a = CoachAssignment(org_id=p.org_id, coach_id=coach_id, member_id=member_id)
    try:
        async with db.begin_nested():
            db.add(a)
            await db.flush()
    except IntegrityError as exc:
        raise AppError(409, "already_assigned") from exc
    await db.refresh(a)
    await audit.record(
        db,
        p,
        "assignment.create",
        target_type="user",
        target_id=member_id,
        ip=ip,
        meta={"coach_id": str(coach_id)},
    )
    return _assignment_item(a)


async def end_assignment(
    db: AsyncSession, p: Principal, assignment_id: uuid.UUID, ip: str
) -> dict[str, Any]:
    a = await db.get(CoachAssignment, assignment_id)
    if a is None:
        raise not_found()
    if a.ended_at is None:
        a.ended_at = datetime.now(UTC)
        await db.flush()
        await audit.record(
            db,
            p,
            "assignment.end",
            target_type="user",
            target_id=a.member_id,
            ip=ip,
            meta={"coach_id": str(a.coach_id)},
        )
    return _assignment_item(a)


async def org_settings(db: AsyncSession, p: Principal) -> dict[str, Any]:
    org = await db.get(Organization, p.org_id)
    if org is None:
        raise not_found()
    return {
        "name": org.name,
        "external_llm_enabled": org.external_llm_enabled,
        "retention_days": org.retention_days,
    }


async def external_llm_enabled(db: AsyncSession, org_id: uuid.UUID) -> bool:
    """기관이 외부 LLM 전송을 허용했는지(SPEC 12장, 기본값 꺼짐)."""
    org = await db.get(Organization, org_id)
    return bool(org and org.external_llm_enabled)


async def update_org_settings(
    db: AsyncSession,
    p: Principal,
    external_llm_enabled: bool | None,
    retention_days: int | None,
    ip: str,
) -> dict[str, Any]:
    org = await db.get(Organization, p.org_id)
    if org is None:
        raise not_found()
    meta: dict[str, Any] = {}
    if external_llm_enabled is not None and external_llm_enabled != org.external_llm_enabled:
        meta["external_llm_enabled"] = {
            "from": org.external_llm_enabled,
            "to": external_llm_enabled,
        }
        org.external_llm_enabled = external_llm_enabled
    if retention_days is not None and retention_days != org.retention_days:
        meta["retention_days"] = {"from": org.retention_days, "to": retention_days}
        org.retention_days = retention_days
    await db.flush()
    if meta:
        await audit.record(
            db, p, "settings.update", target_type="organization", target_id=org.id, ip=ip, meta=meta
        )
    return await org_settings(db, p)


# ── 코치 ──────────────────────────────────────────────


@dataclass(frozen=True)
class AssignedMember:
    user_id: uuid.UUID
    name: str
    subject_id: uuid.UUID
    assigned_at: datetime


async def assigned_members(db: AsyncSession, coach_id: uuid.UUID) -> list[AssignedMember]:
    rows = (
        await db.execute(
            select(User.id, User.name, Membership.subject_id, CoachAssignment.started_at)
            .join(Membership, Membership.user_id == User.id)
            .join(CoachAssignment, CoachAssignment.member_id == User.id)
            .where(CoachAssignment.coach_id == coach_id, CoachAssignment.ended_at.is_(None))
            .order_by(User.name, User.id)
        )
    ).all()
    return [AssignedMember(r.id, r.name, r.subject_id, r.started_at) for r in rows]


async def assigned_member(
    db: AsyncSession, coach_id: uuid.UUID, member_id: uuid.UUID
) -> AssignedMember | None:
    for m in await assigned_members(db, coach_id):
        if m.user_id == member_id:
            return m
    return None


async def user_names(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """같은 기관 사람의 이름. 감사 기록·변경 이력 표시용

    행 수준 보안으로 다른 기관 사람은 보이지 않는다.
    """
    wanted = sorted({i for i in ids if i is not None}, key=str)
    if not wanted:
        return {}
    rows = (
        await db.execute(
            select(User.id, User.name)
            .join(Membership, Membership.user_id == User.id)
            .where(User.id.in_(wanted))
        )
    ).all()
    return {r.id: r.name for r in rows}
