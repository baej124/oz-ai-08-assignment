"""코치: 담당 회원 목록과 상세(SPEC 5.2 C1·C2). 회원 기록을 볼 때마다 감사 기록을 남긴다(SPEC 11.1).

담당이 아닌 회원은 존재를 숨기고 404로 답하되, 시도는 감사 기록에 남긴다.
화면과 확인 필요 표시, 운동 구성 변경은 P6에서 만든다.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CoachPrincipal, CurrentPrincipal, client_ip
from app.core.db import get_db
from app.core.errors import not_found
from app.modules.audit import service as audit
from app.modules.identity import service
from app.modules.sessions import service as sessions

Db = Annotated[AsyncSession, Depends(get_db)]
coach = APIRouter(prefix="/coach", tags=["coach"])


class MemberSummary(BaseModel):
    id: uuid.UUID
    name: str
    last_session_at: datetime | None


class SessionSummary(BaseModel):
    id: uuid.UUID
    status: Literal["in_progress", "completed", "stopped"]
    stop_reason: Literal["tired", "pain", "other"] | None
    started_at: datetime
    ended_at: datetime | None
    engine_version: str
    rep_counts: dict[str, int]


class MemberDetail(BaseModel):
    id: uuid.UUID
    name: str
    sessions: list[SessionSummary]


@coach.get("/members", response_model=list[MemberSummary])
async def list_members(p: CoachPrincipal, db: Db) -> list[MemberSummary]:
    members = await service.assigned_members(db, p.user_id)
    last = await sessions.last_session_at(db, [m.subject_id for m in members])
    return [
        MemberSummary(id=m.user_id, name=m.name, last_session_at=last.get(m.subject_id))
        for m in members
    ]


@coach.get("/members/{member_id}", response_model=MemberDetail)
async def member_detail(
    p: CurrentPrincipal, member_id: uuid.UUID, request: Request, db: Db
) -> MemberDetail:
    # 관리자라도 개인 운동 기록은 볼 수 없다(SPEC 11.1).
    member = await service.assigned_member(db, p.user_id, member_id) if p.role == "coach" else None
    if member is None:
        await audit.record_now(
            p, "member.view_denied", target_type="user", target_id=member_id, ip=client_ip(request)
        )
        raise not_found()
    await audit.record(
        db, p, "member.view", target_type="user", target_id=member_id, ip=client_ip(request)
    )
    recent = await sessions.recent_for_subject(db, member.subject_id)
    return MemberDetail(
        id=member.user_id,
        name=member.name,
        sessions=[SessionSummary.model_validate(s) for s in recent],
    )
