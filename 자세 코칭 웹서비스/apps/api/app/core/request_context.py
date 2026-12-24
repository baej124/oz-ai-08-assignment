"""요청마다 request_id를 붙이고, 요청 한 줄 기록을 남긴다(SPEC 13 관측).

경로는 실제 주소가 아니라 경로 틀(`/api/v1/auth/invitations/{token}/accept`)로 남긴다.
초대 토큰, 쿼리 문자열, 이메일이 로그에 들어가지 않게 하기 위해서다.
"""

import json
import re
import time
import uuid
from contextvars import ContextVar

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = structlog.get_logger()

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_VALID_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def current_request_id() -> str | None:
    return _request_id.get()


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _VALID_ID.match(incoming) else str(uuid.uuid4())
        token = _request_id.set(rid)
        structlog.contextvars.bind_contextvars(request_id=rid)
        started = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", rid.encode()))
            await send(message)

        started_response = False

        async def tracking_send(message: Message) -> None:
            nonlocal started_response
            if message["type"] == "http.response.start":
                started_response = True
            await send_wrapper(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as exc:
            # 예외 메시지에 개인정보가 섞일 수 있어 종류만 남긴다.
            log.error("unhandled_error", error=type(exc).__name__)
            if started_response:
                raise
            await _send_internal_error(send_wrapper, rid)
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None) or "(unmatched)"
            if path != "/api/v1/health/live" and path != "/api/v1/health/ready":
                log.info(
                    "request",
                    method=scope["method"],
                    route=path,
                    status=status,
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
            structlog.contextvars.unbind_contextvars("request_id")
            _request_id.reset(token)


async def _send_internal_error(send: Send, rid: str) -> None:
    body = json.dumps(
        {
            "type": "https://lower-body-coach.local/problems/internal_error",
            "title": "서버에서 문제가 생겼습니다.",
            "status": 500,
            "code": "internal_error",
            "request_id": rid,
        },
        ensure_ascii=False,
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 500,
            "headers": [
                (b"content-type", b"application/problem+json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
