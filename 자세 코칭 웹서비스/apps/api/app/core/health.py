"""의존 서비스(PostgreSQL, Redis) 상태 확인."""

from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

Check = Callable[[], Awaitable[None]]


async def check_database() -> None:
    engine = create_async_engine(get_settings().database_url.get_secret_value())
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


async def check_redis() -> None:
    client = Redis.from_url(get_settings().redis_url)
    try:
        await client.ping()
    finally:
        await client.aclose()


def default_checks() -> dict[str, Check]:
    return {"database": check_database, "redis": check_redis}
