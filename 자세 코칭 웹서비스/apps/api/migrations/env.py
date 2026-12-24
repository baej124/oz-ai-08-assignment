"""Alembic 실행 환경. 소유자 계정(LBC_MIGRATION_DATABASE_URL)으로 접속한다.

실행 중인 서버는 이 계정을 쓰지 않는다. 서버 계정(lbc_app)은 첫 마이그레이션이 만들고 권한을 준다.
"""

import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.models import Base

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = config.attributes.get("url") or os.environ.get("LBC_MIGRATION_DATABASE_URL")
    if not url:
        raise SystemExit("LBC_MIGRATION_DATABASE_URL(소유자 계정 접속 주소)을 설정하세요.")
    return str(url)


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
