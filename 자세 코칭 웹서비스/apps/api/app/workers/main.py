"""arq 작업자 설정과 작업.

실행: arq app.workers.main.WorkerSettings
상태 확인: arq app.workers.main.WorkerSettings --check
"""

import uuid
from typing import Any, ClassVar

import structlog
from arq import Retry
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.db import get_sessionmaker, set_context
from app.core.logging import configure_logging
from app.modules.reports import service as reports

log = structlog.get_logger()


async def ping(ctx: dict[str, Any]) -> str:
    return "pong"


async def generate_report(ctx: dict[str, Any], org_id: str, user_id: str, report_id: str) -> str:
    """리포트 하나: 준비(트랜잭션) → LLM 또는 템플릿(트랜잭션 밖) → 저장(트랜잭션).

    요청 트랜잭션이 끝나기 전에 작업이 먼저 시작될 수 있어, 리포트가 아직 안 보이면 잠시 뒤 다시
    한다.
    어떤 오류가 나도 템플릿으로 끝낸다.
    """
    org, user, rid = uuid.UUID(org_id), uuid.UUID(user_id), uuid.UUID(report_id)
    maker = get_sessionmaker()
    async with maker() as db, db.begin():
        await set_context(db, org, user)
        if not await reports.report_exists(db, rid):
            if ctx.get("job_try", 1) < 5:
                raise Retry(defer=1)
            return "missing"
        job = await reports.prepare_job(db, org, user, rid)
    if job is None:
        return "skipped"
    try:
        result = await reports.produce(job)
    except Exception:
        log.exception("report_job_error")
        result = reports.fallback_template(job, "worker_error")
    async with maker() as db, db.begin():
        await set_context(db, org, user)
        await reports.save_job(db, rid, result)
    return result.source


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging(get_settings().log_level)


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping, generate_report]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    health_check_interval = 10
    # LLM 제한 시간 × 2회보다 길게
    job_timeout = 120
