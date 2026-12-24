"""코치: 담당 회원 목록·상세, 운동 구성(SPEC 5.2 C1~C5).

회원 기록을 볼 때마다 감사 기록을 남긴다(SPEC 11.1).

담당이 아닌 회원은 존재를 숨기고 404로 답하되, 시도는 감사 기록에 남긴다.
관리자라도 개인 운동 기록은 볼 수 없다.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CoachPrincipal, CurrentPrincipal, Principal, client_ip
from app.core.db import get_db
from app.core.errors import not_found
from app.modules.audit import service as audit
from app.modules.identity import service
from app.modules.programs import service as programs
from app.modules.scoring import service as scoring
from app.modules.sessions import service as sessions

Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
coach = APIRouter(prefix="/coach", tags=["coach"])

Quality = Literal["good", "fair", "low"]
Weekday = Annotated[int, Field(ge=0, le=6)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CueCount(BaseModel):
    exercise_id: str
    cue: str = Field(description="운동 정의의 안내 id")
    count: int


class Attention(BaseModel):
    """확인 필요(SPEC 5.2 C5). 색이 아니라 문장으로 보여준다(DESIGN 7.6)."""

    kind: Literal["pain_stop", "inactive"]
    at: datetime | None = Field(None, description="pain_stop: 통증으로 중지한 세션 시작 시각")
    days: int | None = Field(None, description="inactive: 운동 기록이 없는 날 수")


class MemberRow(BaseModel):
    id: uuid.UUID
    name: str
    last_session_at: datetime | None
    week_done: int = Field(description="이번 주(월요일부터, 한국 시간) 운동한 날 수")
    week_planned: int = Field(description="이번 주 오늘까지 운동 구성에 잡힌 날 수")
    quality: Quality | None = Field(description="최근 30일 측정 품질. 기록이 없으면 null")
    top_cue: CueCount | None = Field(description="최근 30일 가장 자주 나온 안내")
    attention: list[Attention]


class ShadowSummary(BaseModel):
    """섀도 모드 모델 결과(시험 중, SPEC 8.1). 회원에게 보이지 않는다."""

    scored_reps: int
    mean_p_correct: float
    model_versions: list[str]


class SessionSummary(BaseModel):
    id: uuid.UUID
    status: Literal["in_progress", "completed", "stopped"]
    stop_reason: Literal["tired", "pain", "other"] | None
    started_at: datetime
    ended_at: datetime | None
    engine_version: str
    rep_counts: dict[str, int]
    exercises: list[str]
    quality: Quality | None
    cues: list[CueCount]
    shadow: ShadowSummary | None = None


class TrendPointOut(BaseModel):
    session_id: uuid.UUID
    started_at: datetime
    exercise_id: str
    unit: Literal["deg", "ratio"]
    value: float | None
    counted: int
    full: int
    unmeasured: int
    target: float | None
    change: Literal["up", "down", "similar", "not_comparable"]
    break_before: bool


class ProgramItemIO(Strict):
    exercise_id: str = Field(min_length=1, max_length=50)
    sets: int = Field(ge=1, le=10)
    reps: int = Field(ge=1, le=50)
    weekdays: list[Weekday] = Field(min_length=1, max_length=7, description="0=월 … 6=일")


class ProgramVersion(BaseModel):
    version: int
    created_at: datetime
    created_by: uuid.UUID
    created_by_name: str | None
    note: str | None
    items: list[ProgramItemIO]


class MemberDetail(BaseModel):
    id: uuid.UUID
    name: str
    assigned_at: datetime
    sessions: list[SessionSummary]
    trends: list[TrendPointOut]
    program: ProgramVersion | None


class ProgramPage(BaseModel):
    member_id: uuid.UUID
    member_name: str
    current: ProgramVersion | None
    history: list[ProgramVersion] = Field(description="최근 판부터(현재 판 포함)")


class ProgramIn(Strict):
    items: list[ProgramItemIO] = Field(min_length=1, max_length=6)
    note: str | None = Field(None, max_length=400, description="회원에게 보이는 메모(200자 이하)")


def _week_planned(program: dict[str, Any] | None, now: datetime) -> int:
    if program is None:
        return 0
    today = sessions.local_date(now).weekday()
    days = {w for i in program["items"] for w in i["weekdays"]}
    return sum(1 for w in days if w <= today)


def _attention(m: service.AssignedMember, o: dict[str, Any], now: datetime) -> list[Attention]:
    out: list[Attention] = []
    if o["pain_stop_at"] is not None:
        out.append(Attention(kind="pain_stop", at=o["pain_stop_at"]))
    since = o["last_session_at"] or m.assigned_at
    days = (sessions.local_date(now) - sessions.local_date(since)).days
    if days >= sessions.ATTENTION_DAYS:
        out.append(Attention(kind="inactive", days=days))
    return out


async def _named(db: AsyncSession, versions: list[dict[str, Any]]) -> list[ProgramVersion]:
    names = await service.user_names(db, [v["created_by"] for v in versions])
    return [
        ProgramVersion.model_validate({**v, "created_by_name": names.get(v["created_by"])})
        for v in versions
    ]


async def _assigned(
    db: AsyncSession, p: Principal, member_id: uuid.UUID, request: Request, denied: str
) -> service.AssignedMember:
    member = await service.assigned_member(db, p.user_id, member_id) if p.role == "coach" else None
    if member is None:
        await audit.record_now(
            p, denied, target_type="user", target_id=member_id, ip=client_ip(request)
        )
        raise not_found()
    return member


# 대상 확인은 본문 검사보다 먼저 한다(담당이 아니면 본문과 상관없이 404).
async def _update_target(
    p: CurrentPrincipal, member_id: uuid.UUID, request: Request, db: Db
) -> service.AssignedMember:
    return await _assigned(db, p, member_id, request, "program.update_denied")


UpdateTarget = Annotated[service.AssignedMember, Depends(_update_target)]


@coach.get("/members", response_model=list[MemberRow])
async def list_members(p: CoachPrincipal, db: Db) -> list[MemberRow]:
    now = datetime.now(UTC)
    members = await service.assigned_members(db, p.user_id)
    overview = await sessions.coach_overview(db, [m.subject_id for m in members], now)
    rows = []
    for m in members:
        o = overview[m.subject_id]
        program = await programs.current_for_member(db, m.user_id)
        rows.append(
            MemberRow(
                id=m.user_id,
                name=m.name,
                last_session_at=o["last_session_at"],
                week_done=o["week_days"],
                week_planned=_week_planned(program, now),
                quality=o["quality"],
                top_cue=o["top_cue"],
                attention=_attention(m, o, now),
            )
        )
    return rows


@coach.get("/members/{member_id}", response_model=MemberDetail)
async def member_detail(
    p: CurrentPrincipal, member_id: uuid.UUID, request: Request, db: Db
) -> MemberDetail:
    member = await _assigned(db, p, member_id, request, "member.view_denied")
    await audit.record(
        db, p, "member.view", target_type="user", target_id=member_id, ip=client_ip(request)
    )
    recent = await sessions.recent_for_subject(db, member.subject_id)
    shadow = await scoring.shadow_summary(db, {s["id"]: s["rep_ids"] for s in recent})
    program = await programs.current_for_member(db, member.user_id)
    return MemberDetail(
        id=member.user_id,
        name=member.name,
        assigned_at=member.assigned_at,
        sessions=[
            SessionSummary.model_validate({**s, "shadow": shadow.get(s["id"])}) for s in recent
        ],
        trends=[
            TrendPointOut.model_validate(t)
            for t in await sessions.trends_for_subject(db, member.subject_id)
        ],
        program=(await _named(db, [program]))[0] if program else None,
    )


@coach.get("/members/{member_id}/program", response_model=ProgramPage)
async def member_program(
    p: CurrentPrincipal, member_id: uuid.UUID, request: Request, db: Db
) -> ProgramPage:
    member = await _assigned(db, p, member_id, request, "program.view_denied")
    await audit.record(
        db, p, "program.view", target_type="user", target_id=member_id, ip=client_ip(request)
    )
    history = await _named(db, await programs.program_history(db, member.user_id))
    return ProgramPage(
        member_id=member.user_id,
        member_name=member.name,
        current=history[0] if history else None,
        history=history,
    )


@coach.put("/members/{member_id}/program", response_model=ProgramVersion)
async def save_member_program(
    member: UpdateTarget,
    p: CurrentPrincipal,
    member_id: uuid.UUID,
    body: ProgramIn,
    request: Request,
    db: Db,
) -> ProgramVersion:
    saved = await programs.save_program(
        db,
        p,
        member.user_id,
        [programs.ItemData(i.exercise_id, i.sets, i.reps, i.weekdays) for i in body.items],
        body.note,
    )
    await audit.record(
        db,
        p,
        "program.update",
        target_type="user",
        target_id=member_id,
        ip=client_ip(request),
        meta={"version": saved["version"], "items": len(saved["items"])},
    )
    return (await _named(db, [saved]))[0]
