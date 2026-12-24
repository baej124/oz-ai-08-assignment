"""로그인 확인과 CSRF 방어(SPEC 11.2).

- 세션: HttpOnly 쿠키 `lbc_session`. DB에는 토큰의 SHA-256만 있다.
- CSRF: 로그인 때 받은 토큰을 상태를 바꾸는 요청의 `X-CSRF-Token` 헤더로 보내야 한다.
  화면은 같은 값을 `lbc_csrf` 쿠키(HttpOnly 아님)에서 읽는다. 서버는 세션에 저장된 해시와 비교한다.
- Origin: 브라우저가 보낸 Origin이 허용 목록에 없으면 막는다.
확인이 끝나면 이 트랜잭션의 기관과 사용자를 설정한다(행 수준 보안).
"""

import hmac
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db, set_context
from app.core.errors import AppError
from app.core.security import token_hash

SESSION_COOKIE = "lbc_session"
CSRF_COOKIE = "lbc_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

Role = Literal["member", "coach", "admin"]


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    org_id: uuid.UUID
    role: Role
    subject_id: uuid.UUID
    session_id: uuid.UUID


def client_ip(request: Request) -> str:
    """nginx가 붙인 X-Forwarded-For의 마지막 값(nginx가 본 주소). 서버는 nginx 뒤에서만 열린다."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is not None and origin not in get_settings().allowed_origins:
        raise AppError(403, "origin_not_allowed")


def set_auth_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    s = get_settings()
    max_age = s.session_hours * 3600
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=max_age,
        httponly=True,
        secure=s.secure_cookies,
        samesite="lax",
        path="/api",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=max_age,
        httponly=False,
        secure=s.secure_cookies,
        samesite="strict",
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/api")
    response.delete_cookie(CSRF_COOKIE, path="/")


async def current_principal(
    request: Request, db: Annotated[AsyncSession, Depends(get_db, scope="function")]
) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AppError(401, "not_authenticated")
    row = (
        await db.execute(
            text(
                "SELECT session_id, user_id, org_id, csrf_hash, role, subject_id "
                "FROM auth_find_session(:h)"
            ),
            {"h": token_hash(token)},
        )
    ).one_or_none()
    if row is None:
        raise AppError(401, "not_authenticated")
    if request.method not in SAFE_METHODS:
        check_origin(request)
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(token_hash(sent), row.csrf_hash):
            raise AppError(403, "csrf_failed")
    await set_context(db, row.org_id, row.user_id)
    return Principal(
        user_id=row.user_id,
        org_id=row.org_id,
        role=row.role,
        subject_id=row.subject_id,
        session_id=row.session_id,
    )


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


def require_role(*roles: Role) -> Callable[[Principal], Awaitable[Principal]]:
    """역할이 다르면 403. 특정 대상을 가리키는 주소는 대신 404를 쓴다(존재 숨김)."""

    async def dep(p: CurrentPrincipal) -> Principal:
        if p.role not in roles:
            raise AppError(403, "forbidden_role")
        return p

    return dep


MemberPrincipal = Annotated[Principal, Depends(require_role("member"))]
CoachPrincipal = Annotated[Principal, Depends(require_role("coach"))]
AdminPrincipal = Annotated[Principal, Depends(require_role("admin"))]
