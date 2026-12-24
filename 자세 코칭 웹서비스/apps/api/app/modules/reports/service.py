"""운동 리포트 공개 함수(SPEC 5.1 U10, 12장).

흐름: 세션이 끝난 뒤 회원이 요청 → (통증 중지) 고정 문구 · (LLM을 쓸 수 없음) 템플릿을 바로 저장
· (쓸 수 있음) 작업 대기열에 넣고 작업자가 LLM을 부른다.
LLM 응답을 쓸 수 없으면 언제나 템플릿으로 끝난다.
외부 전송은 기관 허용 + 회원 동의 + API 키가 모두 있어야 한다. 기본값은 꺼짐.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.config import Settings, get_settings
from app.core.errors import AppError, not_found
from app.modules.consent import service as consent
from app.modules.identity import service as identity
from app.modules.reports.content import PAIN_REPORT, ReportContent, template_report
from app.modules.reports.facts import STOP_TEXT, build_facts
from app.modules.reports.llm import LlmClient, LlmError
from app.modules.reports.models import Report
from app.modules.reports.prompt import PROMPT_VERSION, build_messages
from app.modules.reports.validate import ReportRejected, validate
from app.modules.sessions import service as sessions

log = structlog.get_logger()

# 작업자가 멈춰도 리포트가 나오게: 이 시간보다 오래 기다린 요청은 템플릿으로 끝낸다.
# LLM 제한 시간(30초) × 2회 + 여유
STALE_AFTER = timedelta(seconds=90)
MAX_ATTEMPTS = 2


@dataclass(frozen=True)
class Route:
    """LLM을 쓸 수 있으면 client, 아니면 템플릿을 쓰는 이유(reason)"""

    client: LlmClient | None
    reason: str | None


def choose_route(s: Settings, org_allows: bool, member_consented: bool) -> Route:
    if s.llm_mode == "off":
        return Route(None, "llm_off")
    if not s.llm_base_url or not s.llm_model:
        return Route(None, "not_configured")
    key = s.llm_api_key.get_secret_value() if s.llm_api_key else None
    if s.llm_mode == "external":
        if not org_allows:
            return Route(None, "org_disabled")
        if not member_consented:
            return Route(None, "no_consent")
        if not key:
            return Route(None, "no_api_key")
    # 로컬 모델은 기관 밖으로 보내지 않으므로 외부 전송 동의와 상관없다.
    return Route(LlmClient(s.llm_base_url, s.llm_model, key, s.llm_timeout_s), None)


@dataclass(frozen=True)
class Generated:
    content: ReportContent
    source: str  # llm, template, fixed
    model: str | None
    reason: str | None  # 템플릿·고정 문구를 쓴 이유
    attempts: int


async def generate(facts: dict[str, Any], client: LlmClient) -> Generated:
    """LLM을 부르고 확인한다. 확인에 걸리면 한 번 더, 그래도 안 되면 템플릿.

    제한 시간 초과는 다시 부르지 않는다(회원이 60초 넘게 기다리지 않게).
    """
    reason = "unknown"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw = await client.complete(build_messages(facts))
            return Generated(validate(raw, facts), "llm", client.model, None, attempt)
        except LlmError as e:
            reason = e.code
            if e.code == "timeout":
                return Generated(template_report(facts), "template", None, reason, attempt)
        except ReportRejected as e:
            reason = e.code
        log.info("report_llm_rejected", attempt=attempt, reason=reason)
    return Generated(template_report(facts), "template", None, reason, MAX_ATTEMPTS)


def report_item(r: Report) -> dict[str, Any]:
    return {
        "status": r.status,
        "source": r.source,
        "model": r.model if r.source == "llm" else None,
        "content": r.content,
        "created_at": r.created_at,
    }


async def _facts(db: AsyncSession, s: Any) -> dict[str, Any]:
    detail = await sessions.session_detail(db, s)
    points = await sessions.trends_for_subject(db, s.subject_id)
    return build_facts(detail, points)


def _finish(r: Report, g: Generated) -> None:
    r.status = "done"
    r.source = g.source
    r.model = g.model
    r.prompt_version = PROMPT_VERSION if g.source == "llm" else None
    r.fallback_reason = g.reason
    r.content = g.content.model_dump()
    log.info("report_done", source=g.source, reason=g.reason, attempts=g.attempts)


def is_pain_stop(facts: dict[str, Any]) -> bool:
    return bool(facts["stop_reason"] == STOP_TEXT["pain"])


def _fixed_or_template(facts: dict[str, Any], reason: str) -> Generated:
    if is_pain_stop(facts):
        return Generated(PAIN_REPORT, "fixed", None, "pain_stop", 0)
    return Generated(template_report(facts), "template", None, reason, 0)


async def _route_for(db: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> Route:
    s = get_settings()
    if s.llm_mode != "external":
        return choose_route(s, False, False)
    return choose_route(
        s,
        await identity.external_llm_enabled(db, org_id),
        await consent.has_active(db, user_id, "external_llm"),
    )


async def _existing(db: AsyncSession, session_id: uuid.UUID) -> Report | None:
    return await db.scalar(select(Report).where(Report.session_id == session_id))


async def request_report(
    db: AsyncSession, p: Principal, session_id: uuid.UUID
) -> tuple[Report, bool]:
    """리포트를 만든다(이미 있으면 그대로). (리포트, 작업 대기열에 넣어야 하는지)"""
    s = await sessions.owned_session(db, p, session_id)
    if s.status == "in_progress":
        raise AppError(409, "session_open")
    found = await _existing(db, s.id)
    if found is not None:
        return found, False
    r = Report(org_id=p.org_id, session_id=s.id, status="queued")
    db.add(r)
    route = await _route_for(db, p.org_id, p.user_id)
    facts = await _facts(db, s)
    if is_pain_stop(facts) or route.client is None:
        _finish(r, _fixed_or_template(facts, route.reason or ""))
    await db.flush()
    return r, r.status == "queued"


async def fall_back(db: AsyncSession, r: Report, reason: str) -> None:
    """대기열에 넣지 못했거나 오래 걸리면 템플릿으로 끝낸다."""
    s = await sessions.get_session(db, r.session_id)
    if s is None:
        raise not_found()
    _finish(r, _fixed_or_template(await _facts(db, s), reason))
    await db.flush()


async def get_report(db: AsyncSession, p: Principal, session_id: uuid.UUID) -> Report:
    s = await sessions.owned_session(db, p, session_id)
    r = await _existing(db, s.id)
    if r is None:
        raise not_found()
    if r.status in ("queued", "running") and datetime.now(UTC) - r.created_at > STALE_AFTER:
        await fall_back(db, r, "stale")
    return r


async def report_exists(db: AsyncSession, report_id: uuid.UUID) -> bool:
    return await db.get(Report, report_id) is not None


@dataclass(frozen=True)
class Job:
    facts: dict[str, Any]
    route: Route


async def prepare_job(
    db: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID, report_id: uuid.UUID
) -> Job | None:
    """작업자 1단계(트랜잭션 안): 사실 묶음과 LLM 사용 여부. 이미 끝났으면 None.

    LLM 호출 전에 기관 허용과 회원 동의를 다시 확인한다(요청 뒤 철회했을 수 있다).
    """
    r = await db.get(Report, report_id)
    if r is None or r.status not in ("queued", "running"):
        return None
    s = await sessions.get_session(db, r.session_id)
    if s is None:
        return None
    r.status = "running"
    return Job(await _facts(db, s), await _route_for(db, org_id, user_id))


async def produce(job: Job) -> Generated:
    """작업자 2단계(트랜잭션 밖): LLM 호출 또는 템플릿. DB 연결을 잡고 기다리지 않는다."""
    return await report_for_facts(job.facts, job.route)


async def report_for_facts(facts: dict[str, Any], route: Route) -> Generated:
    """통증 중지 → 고정 문구, LLM을 못 쓰면 → 템플릿, 아니면 LLM(평가 스크립트도 이 함수를 쓴다)."""
    if is_pain_stop(facts) or route.client is None:
        return _fixed_or_template(facts, route.reason or "")
    return await generate(facts, route.client)


def fallback_template(job: Job, reason: str) -> Generated:
    return _fixed_or_template(job.facts, reason)


async def save_job(db: AsyncSession, report_id: uuid.UUID, g: Generated) -> Report | None:
    """작업자 3단계(트랜잭션 안): 저장. 그사이 템플릿으로 끝났으면(오래 걸림) 그대로 둔다."""
    r = await db.get(Report, report_id)
    if r is None or r.status == "done":
        return r
    _finish(r, g)
    await db.flush()
    return r
