"""운동 리포트 주소(SPEC 10): POST(만들기), GET(상태와 내용). 회원 본인만."""

import uuid
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Literal

import structlog
from arq.connections import RedisSettings, create_pool
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentPrincipal
from app.core.config import get_settings
from app.core.db import get_db
from app.modules.reports import service
from app.modules.reports.content import ReportContent

Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
router = APIRouter(tags=["reports"])
log = structlog.get_logger()


class ReportOut(BaseModel):
    status: Literal["queued", "running", "done", "failed"]
    source: Literal["llm", "template", "fixed"] | None = None
    model: str | None = None
    content: ReportContent | None = None
    created_at: datetime


async def enqueue(org_id: uuid.UUID, user_id: uuid.UUID, report_id: uuid.UUID) -> bool:
    """작업 대기열에 넣는다. Redis에 닿지 못하면 False(호출한 쪽이 템플릿으로 끝낸다)."""
    try:
        # 요청을 붙잡지 않게 다시 시도하지 않는다(닿지 않으면 바로 템플릿).
        settings = replace(RedisSettings.from_dsn(get_settings().redis_url), conn_retries=0)
        pool = await create_pool(settings)
        try:
            await pool.enqueue_job(
                "generate_report",
                str(org_id),
                str(user_id),
                str(report_id),
                _job_id=f"report:{report_id}",
            )
        finally:
            await pool.aclose()
    except (TimeoutError, OSError, RedisError) as e:
        log.warning("report_enqueue_failed", error=type(e).__name__)
        return False
    return True


@router.post("/sessions/{session_id}/report", response_model=ReportOut)
async def create_report(
    p: CurrentPrincipal, session_id: uuid.UUID, db: Db, response: Response
) -> ReportOut:
    r, queue = await service.request_report(db, p, session_id)
    if queue and not await enqueue(p.org_id, p.user_id, r.id):
        await service.fall_back(db, r, "queue_unavailable")
    response.status_code = status.HTTP_202_ACCEPTED if r.status != "done" else status.HTTP_200_OK
    return ReportOut.model_validate(service.report_item(r))


@router.get("/sessions/{session_id}/report", response_model=ReportOut)
async def read_report(p: CurrentPrincipal, session_id: uuid.UUID, db: Db) -> ReportOut:
    return ReportOut.model_validate(
        service.report_item(await service.get_report(db, p, session_id))
    )
