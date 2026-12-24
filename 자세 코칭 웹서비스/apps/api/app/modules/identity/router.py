"""로그인, 초대 수락, 내 정보·내 데이터, 관리자(계정·배정·감사 기록·기관 설정) 경로."""

import csv
import io
import json
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    AdminPrincipal,
    CurrentPrincipal,
    MemberPrincipal,
    Principal,
    Role,
    check_origin,
    clear_auth_cookies,
    client_ip,
    set_auth_cookies,
)
from app.core.db import get_db
from app.core.errors import not_found
from app.core.pagination import Page
from app.core.ratelimit import get_redis
from app.core.security import PASSWORD_MAX, PASSWORD_MIN
from app.modules.audit import service as audit
from app.modules.consent import service as consent
from app.modules.identity import service

Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
EMAIL = r"^[^@\s]{1,64}@[^@\s]{1,255}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Strict):
    email: str = Field(pattern=EMAIL, max_length=320)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str


class ConsentOut(BaseModel):
    type: Literal["service", "health", "external_llm", "improvement"]
    document_version: str
    granted_at: datetime


class MeOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    org: OrgOut
    consents: list[ConsentOut]


class LoginOut(BaseModel):
    me: MeOut
    csrf_token: str = Field(
        description="상태를 바꾸는 요청의 X-CSRF-Token 헤더에 넣는다. lbc_csrf 쿠키와 같다."
    )


class AcceptIn(Strict):
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    name: str | None = Field(default=None, min_length=1, max_length=50)


auth = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(tags=["me"])


async def _me_out(db: AsyncSession, principal: Principal) -> MeOut:
    data = await service.me(db, principal)
    return MeOut.model_validate({**data, "consents": await consent.list_active(db, principal)})


async def _logged_in(db: AsyncSession, result: service.LoginResult, response: Response) -> LoginOut:
    set_auth_cookies(response, result.session_token, result.csrf_token)
    return LoginOut(me=await _me_out(db, result.principal), csrf_token=result.csrf_token)


@auth.post("/login", response_model=LoginOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Db,
    redis: Annotated[Redis, Depends(get_redis)],
) -> LoginOut:
    check_origin(request)
    result = await service.login(db, redis, body.email, body.password, client_ip(request))
    return await _logged_in(db, result, response)


@auth.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(p: CurrentPrincipal, db: Db, response: Response) -> None:
    await service.logout(db, p)
    clear_auth_cookies(response)


@auth.post(
    "/invitations/{token}/accept", response_model=LoginOut, status_code=status.HTTP_201_CREATED
)
async def accept_invitation(
    token: Annotated[str, Path(min_length=20, max_length=128)],
    body: AcceptIn,
    request: Request,
    response: Response,
    db: Db,
) -> LoginOut:
    check_origin(request)
    result = await service.accept_invitation(db, token, body.name, body.password)
    return await _logged_in(db, result, response)


@me_router.get("/me", response_model=MeOut)
async def get_me(p: CurrentPrincipal, db: Db) -> MeOut:
    return await _me_out(db, p)


# ── 내 데이터(SPEC 5.1 U11) ──────────────────────────────

CSV_COLUMNS = (
    "session_id",
    "session_started_at",
    "session_status",
    "stop_reason",
    "set_id",
    "exercise_id",
    "exercise_version",
    "target",
    "seq",
    "result",
    "peak",
    "duration_ms",
    "quality",
    "cues",
)


def _csv(data: dict[str, Any]) -> str:
    """반복 하나가 한 줄. 8채널 신호는 JSON 내려받기에만 넣는다."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for s in data["sessions"]:
        for st in s["sets"]:
            for r in st["reps"]:
                w.writerow(
                    [
                        s["id"],
                        s["started_at"].isoformat(),
                        s["status"],
                        s["stop_reason"] or "",
                        st["id"],
                        st["exercise_id"],
                        st["exercise_version"],
                        "" if st["target"] is None else st["target"],
                        r["seq"],
                        r["result"],
                        "" if r["peak"] is None else r["peak"],
                        r["duration_ms"],
                        "" if r["quality"] is None else r["quality"],
                        "|".join(r["cues"]),
                    ]
                )
    return out.getvalue()


@me_router.post("/me/export")
async def export_my_data(
    p: MemberPrincipal,
    request: Request,
    db: Db,
    format: Annotated[Literal["json", "csv"], Query()] = "json",
) -> Response:
    data = await service.export_my_data(db, p, client_ip(request), format)
    if format == "csv":
        # 엑셀에서 한글이 깨지지 않도록 BOM을 붙인다.
        body = "\ufeff" + _csv(data)
        media = "text/csv; charset=utf-8"
    else:
        body = json.dumps(jsonable_encoder(data), ensure_ascii=False, indent=2)
        media = "application/json"
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="my-exercise-data.{format}"',
            "Cache-Control": "no-store",
        },
    )


class DeletionIn(Strict):
    scope: Literal["records", "account"]


class DeletionOut(BaseModel):
    scope: Literal["records", "account"]
    deleted_sessions: int


@me_router.post("/me/deletion-request", response_model=DeletionOut)
async def request_deletion(
    p: MemberPrincipal, body: DeletionIn, request: Request, db: Db, response: Response
) -> DeletionOut:
    out = await service.request_deletion(db, p, body.scope, client_ip(request))
    if body.scope == "account":
        clear_auth_cookies(response)
    return DeletionOut.model_validate(out)


# ── 관리자 ──────────────────────────────────────────────

admin = APIRouter(prefix="/admin", tags=["admin"])


class UserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    status: Literal["active", "disabled", "deletion_requested"]


class UserPage(BaseModel):
    items: list[UserOut]
    next_cursor: str | None


class InviteIn(Strict):
    email: str = Field(pattern=EMAIL, max_length=320)
    name: str = Field(min_length=1, max_length=50)
    role: Role


class InviteOut(BaseModel):
    id: uuid.UUID
    token: str = Field(description="초대 수락 주소에 쓰는 토큰. 이 응답에서 한 번만 보인다.")
    expires_at: datetime
    role: Role


class UserPatch(Strict):
    role: Role | None = None
    status: Literal["active", "disabled"] | None = None


class AssignmentOut(BaseModel):
    id: uuid.UUID
    coach_id: uuid.UUID
    member_id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None


class AssignmentIn(Strict):
    coach_id: uuid.UUID
    member_id: uuid.UUID


class AssignmentPatch(Strict):
    ended: Literal[True]


class AuditEventOut(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_name: str | None = Field(None, description="이 기관 사람이면 이름")
    action: str
    target_type: str | None
    target_id: uuid.UUID | None
    target_name: str | None = Field(None, description="대상이 이 기관 사람이면 이름")
    meta: dict[str, object] | None
    at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    next_cursor: str | None


class SettingsOut(BaseModel):
    name: str
    external_llm_enabled: bool
    retention_days: int


class SettingsPatch(Strict):
    external_llm_enabled: bool | None = None
    retention_days: int | None = Field(default=None, ge=30, le=3650)


def _admin_target(p: CurrentPrincipal) -> Principal:
    """대상 id가 있는 관리자 주소: 관리자가 아니면 존재를 숨기고 404."""
    if p.role != "admin":
        raise not_found()
    return p


AdminTarget = Annotated[Principal, Depends(_admin_target)]


# 대상 확인은 본문 검사보다 먼저 한다(없거나 다른 기관이면 본문과 상관없이 404).
async def _user_target(p: AdminTarget, user_id: uuid.UUID, db: Db) -> Principal:
    await service.require_user(db, user_id)
    return p


async def _assignment_target(p: AdminTarget, assignment_id: uuid.UUID, db: Db) -> Principal:
    await service.require_assignment(db, assignment_id)
    return p


UserTarget = Annotated[Principal, Depends(_user_target)]
AssignmentTarget = Annotated[Principal, Depends(_assignment_target)]


@admin.get("/users", response_model=UserPage)
async def list_users(p: AdminPrincipal, db: Db, page: Annotated[Page, Depends()]) -> UserPage:
    items, cursor = await service.list_users(db, page.cursor, page.limit)
    return UserPage.model_validate({"items": items, "next_cursor": cursor})


@admin.post("/users", response_model=InviteOut, status_code=status.HTTP_201_CREATED)
async def invite_user(p: AdminPrincipal, body: InviteIn, request: Request, db: Db) -> InviteOut:
    out = await service.invite(db, p, body.email, body.name, body.role, client_ip(request))
    return InviteOut.model_validate(out)


@admin.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    p: UserTarget, user_id: uuid.UUID, body: UserPatch, request: Request, db: Db
) -> UserOut:
    out = await service.update_user(db, p, user_id, body.role, body.status, client_ip(request))
    return UserOut.model_validate(out)


@admin.get("/assignments", response_model=list[AssignmentOut])
async def list_assignments(
    p: AdminPrincipal, db: Db, active_only: bool = True
) -> list[AssignmentOut]:
    return [
        AssignmentOut.model_validate(a) for a in await service.list_assignments(db, active_only)
    ]


@admin.post("/assignments", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED)
async def create_assignment(
    p: AdminPrincipal, body: AssignmentIn, request: Request, db: Db
) -> AssignmentOut:
    out = await service.create_assignment(db, p, body.coach_id, body.member_id, client_ip(request))
    return AssignmentOut.model_validate(out)


@admin.patch("/assignments/{assignment_id}", response_model=AssignmentOut)
async def end_assignment(
    p: AssignmentTarget, assignment_id: uuid.UUID, body: AssignmentPatch, request: Request, db: Db
) -> AssignmentOut:
    return AssignmentOut.model_validate(
        await service.end_assignment(db, p, assignment_id, client_ip(request))
    )


@admin.get("/audit-events", response_model=AuditPage)
async def list_audit_events(
    p: AdminPrincipal, db: Db, page: Annotated[Page, Depends()]
) -> AuditPage:
    items, cursor = await audit.list_events(db, page.cursor, page.limit)
    names = await service.user_names(
        db,
        [i["actor_id"] for i in items if i["actor_id"]]
        + [i["target_id"] for i in items if i["target_type"] == "user" and i["target_id"]],
    )
    for i in items:
        i["actor_name"] = names.get(i["actor_id"])
        i["target_name"] = names.get(i["target_id"]) if i["target_type"] == "user" else None
    return AuditPage.model_validate({"items": items, "next_cursor": cursor})


@admin.get("/settings", response_model=SettingsOut)
async def get_org_settings(p: AdminPrincipal, db: Db) -> SettingsOut:
    return SettingsOut.model_validate(await service.org_settings(db, p))


@admin.patch("/settings", response_model=SettingsOut)
async def update_org_settings(
    p: AdminPrincipal, body: SettingsPatch, request: Request, db: Db
) -> SettingsOut:
    out = await service.update_org_settings(
        db, p, body.external_llm_enabled, body.retention_days, client_ip(request)
    )
    return SettingsOut.model_validate(out)
