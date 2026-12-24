from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.health import Check, default_checks
from app.main import app


async def _ok() -> None:
    return None


async def _down() -> None:
    raise ConnectionError("unreachable")


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


def _use(checks: dict[str, Check]) -> None:
    app.dependency_overrides[default_checks] = lambda: checks


async def test_live(client: AsyncClient) -> None:
    r = await client.get("/api/v1/health/live")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_ready_when_all_dependencies_ok(client: AsyncClient) -> None:
    _use({"database": _ok, "redis": _ok})
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json()["checks"] == {"database": "ok", "redis": "ok"}


async def test_ready_reports_unavailable_dependency(client: AsyncClient) -> None:
    _use({"database": _ok, "redis": _down})
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json() == {
        "status": "unavailable",
        "checks": {"database": "ok", "redis": "unavailable"},
    }
