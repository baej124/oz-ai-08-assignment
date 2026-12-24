"""오류 응답: RFC 9457 Problem Details + `code`, `request_id` (SPEC 10).

입력값을 그대로 되돌려 주지 않는다(비밀번호, 이메일이 응답이나 로그에 섞이지 않게).
"""

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import current_request_id

log = structlog.get_logger()

PROBLEM_JSON = "application/problem+json"

_TITLES = {
    400: "잘못된 요청입니다.",
    401: "로그인이 필요합니다.",
    403: "이 작업을 할 수 없습니다.",
    404: "찾을 수 없습니다.",
    405: "허용되지 않은 방법입니다.",
    409: "현재 상태와 맞지 않습니다.",
    422: "입력값을 확인해 주세요.",
    429: "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
    500: "서버에서 문제가 생겼습니다.",
}


class AppError(Exception):
    """업무 규칙 위반. code는 화면이 분기하는 데 쓰는 고정 문자열이다."""

    def __init__(self, status: int, code: str, detail: str | None = None, **extra: Any) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra


def not_found() -> AppError:
    """권한이 없는 대상도 존재 여부를 숨기려고 404로 답한다(SPEC 10)."""
    return AppError(404, "not_found")


def problem(status: int, code: str, detail: str | None = None, **extra: Any) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://lower-body-coach.local/problems/{code}",
        "title": _TITLES.get(status, "오류가 생겼습니다."),
        "status": status,
        "code": code,
        "request_id": current_request_id(),
    }
    if detail:
        body["detail"] = detail
    body.update(extra)
    headers = {"Retry-After": str(extra["retry_after_s"])} if "retry_after_s" in extra else None
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def _validation_errors(exc: RequestValidationError) -> list[dict[str, Any]]:
    # 입력값(input)과 내부 정보(ctx, url)는 빼고 위치와 종류만 알려 준다.
    return [{"loc": list(e.get("loc", ())), "type": e.get("type", "invalid")} for e in exc.errors()]


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return problem(exc.status, exc.code, exc.detail, **exc.extra)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return problem(exc.status_code, code)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return problem(422, "validation_error", errors=_validation_errors(exc))

    # 처리하지 못한 예외는 RequestContextMiddleware가 500 Problem Details로 바꾼다.
