"""마이그레이션과 모델이 같고, 행 수준 보안이 DB 수준에서 동작하는지(SPEC 9.2, PLAN P3)."""

import uuid
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.models import Base


def test_migration_matches_models(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_app_role_cannot_bypass(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        role = conn.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
                "FROM pg_roles WHERE rolname = 'lbc_app'"
            )
        ).one()
        owners = conn.execute(
            text(
                "SELECT count(*) FROM pg_tables "
                "WHERE schemaname = 'public' AND tableowner = 'lbc_app'"
            )
        ).scalar_one()
        no_rls = conn.execute(
            text(
                "SELECT relname FROM pg_class "
                "WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace "
                "AND relname <> 'alembic_version' AND NOT relrowsecurity"
            )
        ).all()
    assert tuple(role) == (False, False, False, False)
    assert owners == 0
    assert no_rls == []


@pytest.fixture
def app_engine(database: Any) -> Any:
    engine = create_engine(database.app_url)
    yield engine
    engine.dispose()


@pytest.fixture
def org_b_session(owner_engine: Engine, demo: dict[str, Any]) -> uuid.UUID:
    """B기관 회원의 운동 세션 하나(소유자 계정으로 직접 넣음)"""
    sid = uuid.uuid4()
    b = demo["b"]
    with owner_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO exercise_sessions (id, org_id, subject_id, status, engine_version) "
                "VALUES (:id, :org, :subj, 'completed', 'test')"
            ),
            {"id": sid, "org": b.org_id, "subj": b.subjects["member1"]},
        )
    return sid


def _set_ctx(conn: Any, org: uuid.UUID | None) -> None:
    conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org) if org else ""})


def test_query_without_org_filter_returns_zero_rows(
    app_engine: Any, demo: dict[str, Any], org_b_session: uuid.UUID
) -> None:
    """SQL에서 기관 조건을 빠뜨려도 다른 기관 행은 0행(PLAN P3 필수 시험)"""
    with app_engine.begin() as c:
        _set_ctx(c, demo["a"].org_id)
        leaked = c.execute(
            text("SELECT count(*) FROM exercise_sessions WHERE id = :id"), {"id": org_b_session}
        ).scalar_one()
        all_orgs = c.execute(text("SELECT DISTINCT org_id FROM exercise_sessions")).scalars().all()
        users = c.execute(
            text("SELECT count(*) FROM users WHERE email LIKE '%.b@demo.invalid'")
        ).scalar_one()
    assert leaked == 0
    assert set(all_orgs) <= {demo["a"].org_id}
    assert users == 0


def test_no_context_sees_nothing(
    app_engine: Any, demo: dict[str, Any], org_b_session: uuid.UUID
) -> None:
    with app_engine.begin() as c:
        counts = {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()  # noqa: S608 - 고정 테이블 이름
            for t in (
                "organizations",
                "users",
                "memberships",
                "exercise_sessions",
                "consents",
                "audit_events",
            )
        }
    assert counts == dict.fromkeys(counts, 0)


def test_cannot_write_into_other_org(app_engine: Any, demo: dict[str, Any]) -> None:
    with pytest.raises(DBAPIError, match="row-level security"), app_engine.begin() as c:
        _set_ctx(c, demo["a"].org_id)
        c.execute(
            text(
                "INSERT INTO exercise_sessions (id, org_id, subject_id, status, engine_version) "
                "VALUES (:id, :org, :subj, 'in_progress', 'x')"
            ),
            {"id": uuid.uuid4(), "org": demo["b"].org_id, "subj": uuid.uuid4()},
        )


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"]
)
def test_audit_events_are_append_only(
    app_engine: Any, demo: dict[str, Any], statement: str
) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"), app_engine.begin() as c:
        _set_ctx(c, demo["a"].org_id)
        c.execute(text(statement))


def test_definer_functions_not_public(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        public = conn.execute(
            text(
                "SELECT p.proname FROM pg_proc p WHERE p.proname LIKE 'auth_find_%' "
                "AND has_function_privilege('public', p.oid, 'EXECUTE')"
            )
        ).all()
    assert public == []
