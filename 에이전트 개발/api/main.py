"""FastAPI 앱: 인증, REST, 장치·대시보드 WebSocket (SPEC 9).

실행:
    uvicorn api.main:app --port 8000
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, col, select
from starlette.exceptions import HTTPException as StarletteHTTPException

from api import auth, db
from api.config import ConfigError, Settings
from api.services.hub import Hub, HubError, anomaly_json, command_json, log_json
from api.services.inference import Monitor
from fleet.scenario import load_scenario

log = logging.getLogger("api")

WS_AUTH_TIMEOUT_S = 3.0
EXPIRED_TEXT = "로그인이 만료됐습니다. 다시 로그인해 주세요."


# ---------------------------------------------------------------------------
# 앱 만들기
# ---------------------------------------------------------------------------


def create_app(settings: Settings | None = None) -> FastAPI:
    """설정으로 앱을 만든다. 설정이 없으면 환경 변수에서 읽는다."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = app.state.settings
        engine = db.make_engine(s.database_url)
        with Session(engine) as session:
            db.upsert_user(session, s.admin_username, auth.hash_password(s.admin_password), "admin")
            db.upsert_user(
                session, s.viewer_username, auth.hash_password(s.viewer_password), "viewer"
            )
        try:
            monitor: Monitor | None = Monitor(s.artifacts)
        except FileNotFoundError as e:
            log.error("모델 없이 시작한다: %s", e)
            monitor = None
        hub = Hub(
            load_scenario(s.scenario),
            engine,
            monitor,
            command_timeout_s=s.command_timeout_s,
            offline_after_s=s.offline_after_s,
        )
        app.state.engine = engine
        app.state.hub = hub
        hub.start()
        try:
            yield
        finally:
            await hub.stop()
            engine.dispose()

    if settings is None:
        try:
            settings = Settings.from_env()
        except ConfigError as e:
            print(str(e), file=sys.stderr)
            raise SystemExit(2) from e

    app = FastAPI(title="보행 관제실 API", lifespan=lifespan)
    app.state.settings = settings
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["*"],
            allow_headers=["*"],
        )
    _register_errors(app)
    _register_routes(app)
    return app


def error(status: int, code: str, message: str) -> JSONResponse:
    """SPEC 9.2 오류 형식."""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


class ApiError(Exception):
    """오류 응답으로 바꿀 예외."""

    def __init__(self, status: int, code: str, message: str) -> None:
        """상태 코드, 오류 코드, 문장."""
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _register_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, e: ApiError) -> JSONResponse:
        return error(e.status, e.code, e.message)

    @app.exception_handler(HubError)
    async def _hub(_: Request, e: HubError) -> JSONResponse:
        return error(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, e: RequestValidationError) -> JSONResponse:
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", []))
        return error(422, "validation_error", f"요청 형식이 맞지 않습니다: {where}")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(e.status_code, "http_error")
        return error(e.status_code, code, str(e.detail))


# ---------------------------------------------------------------------------
# 의존성
# ---------------------------------------------------------------------------


def get_hub(request: Request) -> Hub:
    """허브."""
    return request.app.state.hub


def get_session(request: Request):
    """DB 세션."""
    with Session(request.app.state.engine) as s:
        yield s


def current_user(request: Request) -> auth.Principal:
    """``Authorization: Bearer`` 토큰의 사용자.

    Raises:
        ApiError: 토큰이 없거나 틀렸거나 만료됐을 때 (401).
    """
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise ApiError(401, "unauthorized", "로그인이 필요합니다.")
    try:
        return auth.read_token(request.app.state.settings.jwt_secret, header[7:])
    except auth.AuthError as e:
        if str(e) == "token_expired":
            raise ApiError(
                401, "token_expired", "로그인이 만료됐습니다. 다시 로그인해 주세요."
            ) from e
        raise ApiError(401, "unauthorized", "로그인이 필요합니다.") from e


def admin_user(user: Annotated[auth.Principal, Depends(current_user)]) -> auth.Principal:
    """관리자만.

    Raises:
        ApiError: 조회자일 때 (403).
    """
    if not user.is_admin:
        raise ApiError(403, "forbidden", "조회자 계정은 명령을 보낼 수 없습니다.")
    return user


User = Annotated[auth.Principal, Depends(current_user)]
Admin = Annotated[auth.Principal, Depends(admin_user)]
HubDep = Annotated[Hub, Depends(get_hub)]
SessionDep = Annotated[Session, Depends(get_session)]


# ---------------------------------------------------------------------------
# 요청 본문
# ---------------------------------------------------------------------------


class LoginBody(BaseModel):
    """로그인 요청."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class CommandBody(BaseModel):
    """명령 요청."""

    action: Literal["stop", "resume", "return_to_dock", "goto"]
    target: tuple[float, float] | None = None


# ---------------------------------------------------------------------------
# 라우트
# ---------------------------------------------------------------------------


def _register_routes(app: FastAPI) -> None:  # noqa: C901 - 라우트 목록
    @app.post("/api/auth/login")
    def login(body: LoginBody, request: Request, session: SessionDep) -> dict:
        s: Settings = request.app.state.settings
        row = session.exec(select(db.User).where(db.User.username == body.username)).first()
        ok = auth.verify_password(body.password, row.password_hash if row else auth.DUMMY_HASH)
        if row is None or not ok:
            raise ApiError(401, "bad_credentials", "아이디나 비밀번호가 맞지 않습니다.")
        p = auth.Principal(user_id=row.id, username=row.username, role=row.role)
        token, exp = auth.issue_token(s.jwt_secret, p, s.token_hours)
        return {"access_token": token, "role": p.role, "username": p.username, "expires_in": exp}

    @app.get("/api/auth/me")
    def me(user: User) -> dict:
        return {"id": user.user_id, "username": user.username, "role": user.role}

    @app.get("/api/health")
    def health(hub: HubDep) -> dict:
        return hub.health()

    @app.get("/api/map")
    def map_info(_: User, hub: HubDep) -> dict:
        return hub.map_info()

    @app.get("/api/robots")
    def robots(_: User, hub: HubDep) -> dict:
        return {"robots": hub.fleet_message()["robots"]}

    @app.get("/api/robots/{robot_id}")
    def robot(robot_id: str, _: User, hub: HubDep) -> dict:
        return hub.robot_detail(robot_id)

    @app.get("/api/robots/{robot_id}/trail")
    def trail(
        robot_id: str,
        _: User,
        hub: HubDep,
        seconds: Annotated[float, Query(ge=0, le=600)] = 60,
    ) -> dict:
        return {"robot_id": robot_id, "seconds": seconds, "points": hub.trail(robot_id, seconds)}

    @app.post("/api/robots/{robot_id}/commands", status_code=202)
    async def command(robot_id: str, body: CommandBody, user: Admin, hub: HubDep) -> dict:
        return await hub.send_command(user, robot_id, body.action, body.target)

    @app.get("/api/commands")
    def commands(
        _: User,
        session: SessionDep,
        robot_id: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict:
        q = select(db.Command, db.User.username).join(
            db.User, db.User.id == db.Command.user_id, isouter=True
        )
        if robot_id:
            q = q.where(db.Command.robot_id == robot_id)
        rows = session.exec(q.order_by(col(db.Command.created_at).desc()).limit(limit)).all()
        return {"items": [command_json(c, name) for c, name in rows]}

    @app.get("/api/logs")
    def logs(
        _: User,
        session: SessionDep,
        robot_id: str | None = None,
        kind: str | None = None,
        level: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        cursor: int | None = None,
    ) -> dict:
        q = select(db.Log)
        if robot_id:
            q = q.where(db.Log.robot_id == robot_id)
        if kind:
            q = q.where(col(db.Log.kind).in_(kind.split(",")))
        if level:
            q = q.where(col(db.Log.level).in_(level.split(",")))
        if since:
            q = q.where(db.Log.created_at >= since)
        if until:
            q = q.where(db.Log.created_at < until)
        if cursor:
            q = q.where(col(db.Log.id) < cursor)
        rows = session.exec(q.order_by(col(db.Log.id).desc()).limit(limit + 1)).all()
        more = len(rows) > limit
        rows = rows[:limit]
        return {
            "items": [log_json(r) for r in rows],
            "next_cursor": rows[-1].id if more and rows else None,
        }

    @app.get("/api/anomalies")
    def anomalies(
        _: User,
        session: SessionDep,
        robot_id: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict:
        q = select(db.Anomaly)
        if robot_id:
            q = q.where(db.Anomaly.robot_id == robot_id)
        rows = session.exec(q.order_by(col(db.Anomaly.id).desc()).limit(limit)).all()
        return {"items": [anomaly_json(r) for r in rows]}

    @app.get("/api/anomalies/{anomaly_id}")
    def anomaly(anomaly_id: int, _: User, session: SessionDep) -> dict:
        row = session.get(db.Anomaly, anomaly_id)
        if row is None:
            raise ApiError(404, "anomaly_not_found", "그런 이상 이벤트가 없습니다.")
        return anomaly_json(row)

    @app.get("/api/metrics")
    def metrics(_: User, request: Request) -> dict:
        art = request.app.state.settings.artifacts
        out = {}
        for name in ("metrics.json", "export.json", "thresholds.json"):
            p = art / name
            if p.exists():
                out[name.removesuffix(".json")] = json.loads(p.read_text(encoding="utf-8"))
        if not out:
            raise ApiError(404, "metrics_not_found", "모델 성능 파일이 없습니다.")
        return out

    @app.post("/api/demo/reset")
    async def demo_reset(user: Admin, hub: HubDep) -> dict:
        return {"robots_reset": await hub.demo_reset(user)}

    # ------------------------------------------------------------ WebSocket

    @app.websocket("/ws/device/{robot_id}")
    async def device_ws(ws: WebSocket, robot_id: str) -> None:
        s: Settings = ws.app.state.settings
        hub: Hub = ws.app.state.hub
        if robot_id not in hub.robots or not auth.check_device_token(
            s.device_tokens, robot_id, ws.headers.get("authorization")
        ):
            await ws.close(code=4401)
            return
        await ws.accept()
        hub.device_connected(robot_id, ws)
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    hub.handle_device_text(robot_id, raw)
                except ValidationError as e:
                    log.warning("%s 잘못된 장치 메시지: %s", robot_id, e.errors()[:1])
        except WebSocketDisconnect:
            pass
        finally:
            hub.device_disconnected(robot_id, ws)

    @app.websocket("/ws/dashboard")
    async def dashboard_ws(ws: WebSocket) -> None:
        s: Settings = ws.app.state.settings
        hub: Hub = ws.app.state.hub
        await ws.accept()
        try:
            first = await asyncio.wait_for(ws.receive_json(), timeout=WS_AUTH_TIMEOUT_S)
            if not isinstance(first, dict) or first.get("type") != "auth":
                raise auth.AuthError("invalid_token")
            user = auth.read_token(s.jwt_secret, str(first.get("token", "")))
        except (TimeoutError, auth.AuthError, ValueError, WebSocketDisconnect) as e:
            code = "token_expired" if str(e) == "token_expired" else "unauthorized"
            try:
                await ws.send_json({"type": "error", "code": code})
                await ws.close(code=4401)
            except Exception:  # noqa: BLE001 - 이미 끊겼으면 무시
                pass
            return
        client = hub.add_client(user)
        await ws.send_json({"type": "hello", "username": user.username, "role": user.role})
        await ws.send_json(hub.fleet_message())

        async def sender() -> None:
            while True:
                await ws.send_json(await client.queue.get())

        send_task = asyncio.create_task(sender())
        try:
            while True:
                data = await ws.receive_json()
                if isinstance(data, dict) and data.get("type") == "subscribe":
                    rid = data.get("robot_id")
                    client.subscribed = rid if rid in hub.robots else None
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            send_task.cancel()
            await asyncio.gather(send_task, return_exceptions=True)
            hub.remove_client(client)


def _lazy_app() -> FastAPI:
    return create_app()


class _LazyApp:
    """``uvicorn api.main:app``으로 불릴 때 처음 접근하는 순간 앱을 만든다.

    테스트에서 ``api.main``을 불러와도 환경 변수 검사가 일어나지 않게 한다.
    """

    _app: FastAPI | None = None

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if self._app is None:
            self._app = _lazy_app()
        await self._app(scope, receive, send)


app = _LazyApp()
