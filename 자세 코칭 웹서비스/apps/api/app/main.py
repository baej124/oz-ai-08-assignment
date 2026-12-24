"""FastAPI 진입점. 모든 경로는 /api/v1 아래에 둔다(SPEC 10)."""

import asyncio
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, FastAPI
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.health import Check, default_checks
from app.core.logging import configure_logging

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
    app = FastAPI(title="하체 운동 코치 API", version="0.1.0", openapi_url="/api/v1/openapi.json")
    api = APIRouter(prefix="/api/v1")
    api.include_router(health)
    app.include_router(api)
    return app


app = create_app()
