"""DB 연결과 요청별 기관 정보.

행 수준 보안(SPEC 6.1, 9.2): 트랜잭션마다 `app.org_id`, `app.user_id`를 트랜잭션 범위로 설정한다.
설정하지 않으면 정책 조건이 NULL이 되어 업무 테이블에서 0행이 보인다.
"""

import uuid
from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


@lru_cache
def get_engine() -> AsyncEngine:
    s = get_settings()
    if s.env == "test":
        # 시험은 함수마다 이벤트 루프가 바뀌므로 연결을 재사용하지 않는다.
        return create_async_engine(s.database_url.get_secret_value(), poolclass=NullPool)
    return create_async_engine(s.database_url.get_secret_value(), pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def set_context(
    db: AsyncSession, org_id: uuid.UUID | None, user_id: uuid.UUID | None
) -> None:
    """이 트랜잭션에서 볼 수 있는 기관과 사용자를 정한다. 트랜잭션이 끝나면 사라진다."""
    await db.execute(
        text("SELECT set_config('app.org_id', :o, true), set_config('app.user_id', :u, true)"),
        {"o": str(org_id) if org_id else "", "u": str(user_id) if user_id else ""},
    )


async def get_db() -> AsyncIterator[AsyncSession]:
    """요청 하나 = 트랜잭션 하나. 오류가 나면 되돌린다.

    `Depends(get_db, scope="function")`로 쓴다. 그래야 응답을 보내기 전에 커밋한다.
    기본값("request")은 응답을 보낸 뒤 커밋해서, 201을 받고 바로 보낸 다음 요청이
    그 행을 못 찾을 수 있다(P8 부하 시험).
    """
    async with get_sessionmaker()() as db, db.begin():
        yield db
