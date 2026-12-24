"""FastAPI 진입점. 모든 경로는 /api/v1 아래에 둔다(SPEC 10)."""

import asyncio
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, FastAPI
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.health import Check, default_checks
from app.core.logging import configure_logging
from app.core.request_context import RequestContextMiddleware
from app.modules.consent.router import router as consent_router
from app.modules.identity.coach_router import coach
from app.modules.identity.router import admin, auth, me_router
from app.modules.programs.router import router as programs_router
from app.modules.reports.router import router as reports_router
from app.modules.sessions.router import router as sessions_router

log = structlog.get_logger()

health = APIRouter(prefix="/health", tags=["health"])


@health.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@health.get("/ready")
async def ready(checks: Annotated[dict[str, Check], Depends(default_checks)]) -> JSONResponse:
    results: dict[str, str] = {}
    for name, check in checks.items():
        try:
            await asyncio.wait_for(check(), timeout=2.0)
            results[name] = "ok"
        except Exception as exc:  # 의존 서비스 오류는 종류만 기록한다.
            results[name] = "unavailable"
            log.warning("readiness_check_unavailable", check=name, error=type(exc).__name__)
    ok = all(v == "ok" for v in results.values())
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "unavailable", "checks": results},
    )


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="하체 운동 코치 API",
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs" if settings.env != "prod" else None,
        redoc_url=None,
    )
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    api = APIRouter(prefix="/api/v1")
    routers = (
        health,
        auth,
        me_router,
        consent_router,
        programs_router,
        sessions_router,
        reports_router,
        coach,
        admin,
    )
    for router in routers:
        api.include_router(router)
    app.include_router(api)
    return app


app = create_app()
