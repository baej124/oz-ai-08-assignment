"""DB 시험 준비.

- 소유자 계정(LBC_MIGRATION_DATABASE_URL)으로 `<DB>_test`를 새로 만들고 마이그레이션한다.
- 서버는 운영과 같이 `lbc_app` 계정으로 접속한다(행 수준 보안을 받는다).
- 시연 데이터(가상 기관 A·B)를 넣는다.
DB 주소가 없으면 DB 시험은 건너뛴다(그 이유를 출력한다).
"""

import asyncio
import os
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.orm import Session

API_DIR = Path(__file__).resolve().parents[1]
DEMO_PASSWORD = "demo-password-for-tests"  # noqa: S105 (시험 전용 값)
TEST_REDIS_DB = 15


# psycopg 비동기는 Windows 기본 루프(Proactor)를 지원하지 않는다.
# 컨테이너(Linux)에서는 이 훅을 두지 않아 기본 루프를 그대로 쓴다.
if sys.platform == "win32":

    def pytest_asyncio_loop_factories(
        config: pytest.Config, item: pytest.Item
    ) -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
        return {"selector": asyncio.SelectorEventLoop}


@dataclass
class Db:
    owner_url: URL
    app_url: URL


def _owner_admin_url() -> URL | None:
    raw = os.environ.get("LBC_MIGRATION_DATABASE_URL")
    return make_url(raw) if raw else None


@pytest.fixture(scope="session")
def database() -> Iterator[Db]:
    admin_url = _owner_admin_url()
    app_password = os.environ.get("LBC_APP_DB_PASSWORD")
    if admin_url is None or not app_password:
        pytest.skip("LBC_MIGRATION_DATABASE_URL, LBC_APP_DB_PASSWORD가 없어 DB 시험을 건너뜁니다.")
    test_name = f"{admin_url.database}_test"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{test_name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{test_name}"'))
    admin.dispose()

    owner_url = admin_url.set(database=test_name)
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.attributes["url"] = owner_url.render_as_string(hide_password=False)
    command.upgrade(cfg, "head")

    app_url = owner_url.set(username="lbc_app", password=app_password)
    redis_url = os.environ.get("LBC_REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0]
    os.environ.update(
        {
            "LBC_ENV": "test",
            "LBC_DATABASE_URL": app_url.render_as_string(hide_password=False),
            "LBC_REDIS_URL": f"{redis_url}/{TEST_REDIS_DB}",
        }
    )
    from app.core import db as core_db
    from app.core import ratelimit
    from app.core.config import get_settings

    get_settings.cache_clear()
    core_db.get_engine.cache_clear()
    core_db.get_sessionmaker.cache_clear()
    ratelimit.get_redis.cache_clear()
    yield Db(owner_url, app_url)


@pytest.fixture(scope="session")
def owner_engine(database: Db) -> Iterator[Engine]:
    engine = create_engine(database.owner_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def demo(owner_engine: Engine) -> dict[str, Any]:
    from app.seed import seed

    with Session(owner_engine) as db, db.begin():
        return dict(seed(db, DEMO_PASSWORD))


@pytest.fixture
async def redis(database: Db) -> AsyncIterator[Any]:
    from redis.asyncio import Redis

    client = Redis.from_url(os.environ["LBC_REDIS_URL"])
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.fixture
async def app(database: Db, redis: Any) -> AsyncIterator[Any]:
    from app.core.ratelimit import get_redis
    from app.main import create_app

    application = create_app()
    application.dependency_overrides[get_redis] = lambda: redis
    yield application


class Client:
    """로그인한 사용자 한 명. 상태를 바꾸는 요청에는 CSRF 헤더를 붙인다."""

    def __init__(self, http: AsyncClient) -> None:
        self.http = http
        self.csrf: str | None = None
        self.me: dict[str, Any] = {}

    async def login(self, email: str, password: str = DEMO_PASSWORD) -> Response:
        r = await self.http.post("/api/v1/auth/login", json={"email": email, "password": password})
        if r.status_code == 200:
            self.csrf = r.json()["csrf_token"]
            self.me = r.json()["me"]
        return r

    def _headers(self, extra: dict[str, str] | None) -> dict[str, str]:
        h = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        return {**h, **(extra or {})}

    async def get(self, path: str, **kw: Any) -> Response:
        return await self.http.get(f"/api/v1{path}", **kw)

    async def request(
        self, method: str, path: str, json: Any = None, headers: dict[str, str] | None = None
    ) -> Response:
        return await self.http.request(
            method, f"/api/v1{path}", json=json, headers=self._headers(headers)
        )

    async def post(
        self, path: str, json: Any = None, headers: dict[str, str] | None = None
    ) -> Response:
        return await self.request("POST", path, json, headers)

    async def patch(self, path: str, json: Any = None) -> Response:
        return await self.request("PATCH", path, json)

    async def put(self, path: str, json: Any = None) -> Response:
        return await self.request("PUT", path, json)

    async def delete(self, path: str) -> Response:
        return await self.request("DELETE", path)


@pytest.fixture
async def make_client(app: Any) -> AsyncIterator[Any]:
    opened: list[AsyncClient] = []

    async def make(email: str | None = None) -> Client:
        http = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        opened.append(http)
        c = Client(http)
        if email:
            r = await c.login(email)
            assert r.status_code == 200, r.text
        return c

    yield make
    for h in opened:
        await h.aclose()


def email(local: str, org: str) -> str:
    from app.seed import demo_email

    return demo_email(local, org)


def new_key() -> str:
    return f"key-{uuid.uuid4()}"
