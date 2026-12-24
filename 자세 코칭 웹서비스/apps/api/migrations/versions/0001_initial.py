"""SPEC 9.2 테이블, 행 수준 보안, 애플리케이션 계정

Revision ID: 0001
Revises:

- 테이블은 모델(app/models.py)에서 자동 생성했다.
  모델과 다르면 시험(test_schema)이 멈춘다.
- 서버는 `lbc_app` 계정으로 접속한다.
  이 계정은 슈퍼유저가 아니고 테이블 소유자도 아니며 BYPASSRLS가 없다.
- 모든 업무 테이블은 `org_id = app_org()`인 행만 보인다. 요청마다 서버가 트랜잭션 범위로 설정한다.
- 로그인 전 조회(이메일, 세션 토큰, 초대 토큰)는 기관을 모르므로 SECURITY DEFINER 함수로만 한다.
- 감사 기록은 추가와 조회만 허용한다.
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

APP_ROLE = "lbc_app"

# org_id 열로 기관을 나누는 테이블
ORG_TABLES = (
    "memberships",
    "coach_assignments",
    "invitations",
    "auth_sessions",
    "consents",
    "programs",
    "program_items",
    "exercise_sessions",
    "session_sets",
    "reps",
    "idempotency_keys",
    "model_scores",
    "reports",
    "audit_events",
)
# 애플리케이션 계정 권한. 감사 기록은 추가·조회만, 기관은 조회·설정 변경만, 사용자는 삭제 불가.
GRANTS = {
    "organizations": "SELECT, UPDATE",
    "users": "SELECT, INSERT, UPDATE",
    "audit_events": "SELECT, INSERT",
    **{t: "SELECT, INSERT, UPDATE, DELETE" for t in ORG_TABLES if t != "audit_events"},
}

CONTEXT_FUNCTIONS = """
CREATE FUNCTION app_org() RETURNS uuid LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('app.org_id', true), '')::uuid $$;
CREATE FUNCTION app_user() RETURNS uuid LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;
"""

# 로그인 전 조회. 필요한 열만 돌려주고, 만료·철회·비활성은 여기서 거른다.
DEFINER_FUNCTIONS = """
CREATE FUNCTION auth_find_login(p_email text)
RETURNS TABLE (
  user_id uuid, password_hash text, status text, org_id uuid, role text, subject_id uuid
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.id, u.password_hash, u.status, m.org_id, m.role, m.subject_id
  FROM users u JOIN memberships m ON m.user_id = u.id
  WHERE u.email = p_email
$$;

CREATE FUNCTION auth_find_session(p_token_hash text)
RETURNS TABLE (
  session_id uuid, user_id uuid, org_id uuid, csrf_hash text, role text, subject_id uuid
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT s.id, s.user_id, s.org_id, s.csrf_hash, m.role, m.subject_id
  FROM auth_sessions s
  JOIN users u ON u.id = s.user_id
  JOIN memberships m ON m.user_id = s.user_id AND m.org_id = s.org_id
  WHERE s.token_hash = p_token_hash
    AND s.revoked_at IS NULL AND s.expires_at > now() AND u.status = 'active'
$$;

CREATE FUNCTION auth_find_invitation(p_token_hash text)
RETURNS TABLE (invitation_id uuid, org_id uuid, email text, name text, role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT i.id, i.org_id, i.email, i.name, i.role
  FROM invitations i
  WHERE i.token_hash = p_token_hash AND i.accepted_at IS NULL AND i.expires_at > now()
$$;
"""
DEFINER_SIGNATURES = (
    "auth_find_login(text)",
    "auth_find_session(text)",
    "auth_find_invitation(text)",
)


def _create_app_role() -> None:
    password = os.environ.get("LBC_APP_DB_PASSWORD")
    if not password:
        raise SystemExit("LBC_APP_DB_PASSWORD(서버 계정 비밀번호)를 설정하세요.")
    quoted = password.replace("'", "''")
    bind = op.get_bind()
    bind.exec_driver_sql(
        f"""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            CREATE ROLE {APP_ROLE} LOGIN;
          END IF;
        END $$;
        """
    )
    # 비밀번호가 SQL 기록에 남지 않도록 로그 수준을 낮게 둔다(alembic.ini).
    bind.exec_driver_sql(
        f"ALTER ROLE {APP_ROLE} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS "
        f"NOREPLICATION PASSWORD '{quoted}'"
    )
    bind.exec_driver_sql(
        f"DO $$ BEGIN EXECUTE format('GRANT CONNECT ON DATABASE %%I TO {APP_ROLE}', "
        f"current_database()); END $$;"
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")


def _secure() -> None:
    _create_app_role()
    op.execute(CONTEXT_FUNCTIONS)
    op.execute(DEFINER_FUNCTIONS)
    for sig in DEFINER_SIGNATURES:
        op.execute(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {sig} TO {APP_ROLE}")

    for table, privileges in GRANTS.items():
        op.execute(f"GRANT {privileges} ON {table} TO {APP_ROLE}")

    for table in ORG_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY org_isolation ON {table} "
            f"USING (org_id = app_org()) WITH CHECK (org_id = app_org())"
        )
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY org_isolation ON organizations "
        "USING (id = app_org()) WITH CHECK (id = app_org())"
    )
    # 사용자는 본인이거나 같은 기관에 속한 사람만 보인다(memberships도 행 수준 보안을 받는다).
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    same_org = "id = app_user() OR EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = users.id)"
    op.execute(f"CREATE POLICY same_org ON users USING ({same_org}) WITH CHECK ({same_org})")


revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "organizations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "external_llm_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("retention_days", sa.Integer(), server_default=sa.text("365"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "retention_days BETWEEN 30 AND 3650", name=op.f("ck_organizations_retention_range")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organizations")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'disabled', 'deletion_requested')",
            name=op.f("ck_users_status_values"),
        ),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lower")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=True),
        sa.Column("target_id", sa.UUID(), nullable=True),
        sa.Column("ip_hash", sa.Text(), nullable=True),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_audit_events_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index("ix_audit_events_org_at", "audit_events", ["org_id", "at"], unique=False)
    op.create_index(op.f("ix_audit_events_org_id"), "audit_events", ["org_id"], unique=False)
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("csrf_hash", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_auth_sessions_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_auth_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_sessions_token_hash")),
    )
    op.create_index(op.f("ix_auth_sessions_org_id"), "auth_sessions", ["org_id"], unique=False)
    op.create_index(op.f("ix_auth_sessions_user_id"), "auth_sessions", ["user_id"], unique=False)
    op.create_table(
        "coach_assignments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("coach_id", sa.UUID(), nullable=False),
        sa.Column("member_id", sa.UUID(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["coach_id"],
            ["users.id"],
            name=op.f("fk_coach_assignments_coach_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["users.id"],
            name=op.f("fk_coach_assignments_member_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_coach_assignments_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_assignments")),
    )
    op.create_index(
        op.f("ix_coach_assignments_coach_id"), "coach_assignments", ["coach_id"], unique=False
    )
    op.create_index(
        op.f("ix_coach_assignments_member_id"), "coach_assignments", ["member_id"], unique=False
    )
    op.create_index(
        op.f("ix_coach_assignments_org_id"), "coach_assignments", ["org_id"], unique=False
    )
    op.create_index(
        "uq_coach_assignments_active",
        "coach_assignments",
        ["coach_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "consents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("document_version", sa.Text(), nullable=False),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "type IN ('service', 'health', 'external_llm', 'improvement')",
            name=op.f("ck_consents_type_values"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_consents_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_consents_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consents")),
    )
    op.create_index(op.f("ix_consents_org_id"), "consents", ["org_id"], unique=False)
    op.create_index(
        "uq_consents_active",
        "consents",
        ["user_id", "type"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "exercise_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("stop_reason", sa.Text(), nullable=True),
        sa.Column("engine_version", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "status IN ('in_progress', 'completed', 'stopped')",
            name=op.f("ck_exercise_sessions_status_values"),
        ),
        sa.CheckConstraint(
            "stop_reason IS NULL OR stop_reason IN ('tired', 'pain', 'other')",
            name=op.f("ck_exercise_sessions_stop_reason_values"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_exercise_sessions_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exercise_sessions")),
    )
    op.create_index(
        op.f("ix_exercise_sessions_org_id"), "exercise_sessions", ["org_id"], unique=False
    )
    op.create_index(
        op.f("ix_exercise_sessions_subject_id"), "exercise_sessions", ["subject_id"], unique=False
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("status_code", sa.SmallInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_idempotency_keys_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_idempotency_keys_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_keys")),
        sa.UniqueConstraint("user_id", "key", name=op.f("uq_idempotency_keys_user_id_key")),
    )
    op.create_index(
        op.f("ix_idempotency_keys_org_id"), "idempotency_keys", ["org_id"], unique=False
    )
    op.create_table(
        "invitations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("invited_by", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('member', 'coach', 'admin')", name=op.f("ck_invitations_role_values")
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["users.id"],
            name=op.f("fk_invitations_invited_by_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_invitations_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invitations_token_hash")),
    )
    op.create_index(op.f("ix_invitations_invited_by"), "invitations", ["invited_by"], unique=False)
    op.create_index(op.f("ix_invitations_org_id"), "invitations", ["org_id"], unique=False)
    op.create_table(
        "memberships",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('member', 'coach', 'admin')", name=op.f("ck_memberships_role_values")
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_memberships_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_memberships_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memberships")),
        sa.UniqueConstraint("subject_id", name=op.f("uq_memberships_subject_id")),
        sa.UniqueConstraint("user_id", name=op.f("uq_memberships_user_id")),
    )
    op.create_index(op.f("ix_memberships_org_id"), "memberships", ["org_id"], unique=False)
    op.create_table(
        "programs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("member_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_programs_created_by_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["users.id"],
            name=op.f("fk_programs_member_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_programs_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_programs")),
        sa.UniqueConstraint("member_id", "version", name=op.f("uq_programs_member_id_version")),
    )
    op.create_index(op.f("ix_programs_created_by"), "programs", ["created_by"], unique=False)
    op.create_index(op.f("ix_programs_org_id"), "programs", ["org_id"], unique=False)
    op.create_table(
        "program_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("program_id", sa.UUID(), nullable=False),
        sa.Column("exercise_id", sa.Text(), nullable=False),
        sa.Column("sets", sa.SmallInteger(), nullable=False),
        sa.Column("reps", sa.SmallInteger(), nullable=False),
        sa.Column("weekdays", postgresql.ARRAY(sa.SmallInteger()), nullable=False),
        sa.CheckConstraint("reps BETWEEN 1 AND 50", name=op.f("ck_program_items_reps_range")),
        sa.CheckConstraint("sets BETWEEN 1 AND 10", name=op.f("ck_program_items_sets_range")),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_program_items_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["program_id"],
            ["programs.id"],
            name=op.f("fk_program_items_program_id_programs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_program_items")),
    )
    op.create_index(op.f("ix_program_items_org_id"), "program_items", ["org_id"], unique=False)
    op.create_index(
        op.f("ix_program_items_program_id"), "program_items", ["program_id"], unique=False
    )
    op.create_table(
        "reports",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')",
            name=op.f("ck_reports_status_values"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_reports_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["exercise_sessions.id"],
            name=op.f("fk_reports_session_id_exercise_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
    )
    op.create_index(op.f("ix_reports_org_id"), "reports", ["org_id"], unique=False)
    op.create_index(op.f("ix_reports_session_id"), "reports", ["session_id"], unique=False)
    op.create_table(
        "session_sets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("exercise_id", sa.Text(), nullable=False),
        sa.Column("exercise_version", sa.Integer(), nullable=False),
        sa.Column("target", sa.Float(), nullable=True),
        sa.Column("calibration_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_session_sets_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["exercise_sessions.id"],
            name=op.f("fk_session_sets_session_id_exercise_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_session_sets")),
    )
    op.create_index(op.f("ix_session_sets_org_id"), "session_sets", ["org_id"], unique=False)
    op.create_index(
        op.f("ix_session_sets_session_id"), "session_sets", ["session_id"], unique=False
    )
    op.create_table(
        "reps",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("set_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.SmallInteger(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("started_at_ms", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("peak", sa.Float(), nullable=True),
        sa.Column("quality", sa.Float(), nullable=True),
        sa.Column("cues", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("features", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "result IN ('full', 'partial', 'unmeasured')", name=op.f("ck_reps_result_values")
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_reps_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["set_id"],
            ["session_sets.id"],
            name=op.f("fk_reps_set_id_session_sets"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reps")),
        sa.UniqueConstraint("set_id", "seq", name=op.f("uq_reps_set_id_seq")),
    )
    op.create_index(op.f("ix_reps_org_id"), "reps", ["org_id"], unique=False)
    op.create_table(
        "model_scores",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("rep_id", sa.UUID(), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("shadow", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_model_scores_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rep_id"], ["reps.id"], name=op.f("fk_model_scores_rep_id_reps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_scores")),
    )
    op.create_index(op.f("ix_model_scores_org_id"), "model_scores", ["org_id"], unique=False)
    op.create_index(op.f("ix_model_scores_rep_id"), "model_scores", ["rep_id"], unique=False)
    # ### end Alembic commands ###
    _secure()


def downgrade() -> None:
    # users 정책이 memberships를 참조하므로 먼저 지운다.
    op.execute("DROP POLICY IF EXISTS same_org ON users")
    for sig in DEFINER_SIGNATURES:
        op.execute(f"DROP FUNCTION IF EXISTS {sig}")
    # 계정은 여러 DB가 함께 쓸 수 있어 지우지 않고, 이 DB의 권한만 거둔다.
    op.execute(f"REVOKE ALL ON SCHEMA public FROM {APP_ROLE}")
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index(op.f("ix_model_scores_rep_id"), table_name="model_scores")
    op.drop_index(op.f("ix_model_scores_org_id"), table_name="model_scores")
    op.drop_table("model_scores")
    op.drop_index(op.f("ix_reps_org_id"), table_name="reps")
    op.drop_table("reps")
    op.drop_index(op.f("ix_session_sets_session_id"), table_name="session_sets")
    op.drop_index(op.f("ix_session_sets_org_id"), table_name="session_sets")
    op.drop_table("session_sets")
    op.drop_index(op.f("ix_reports_session_id"), table_name="reports")
    op.drop_index(op.f("ix_reports_org_id"), table_name="reports")
    op.drop_table("reports")
    op.drop_index(op.f("ix_program_items_program_id"), table_name="program_items")
    op.drop_index(op.f("ix_program_items_org_id"), table_name="program_items")
    op.drop_table("program_items")
    op.drop_index(op.f("ix_programs_org_id"), table_name="programs")
    op.drop_index(op.f("ix_programs_created_by"), table_name="programs")
    op.drop_table("programs")
    op.drop_index(op.f("ix_memberships_org_id"), table_name="memberships")
    op.drop_table("memberships")
    op.drop_index(op.f("ix_invitations_org_id"), table_name="invitations")
    op.drop_index(op.f("ix_invitations_invited_by"), table_name="invitations")
    op.drop_table("invitations")
    op.drop_index(op.f("ix_idempotency_keys_org_id"), table_name="idempotency_keys")
    op.drop_table("idempotency_keys")
    op.drop_index(op.f("ix_exercise_sessions_subject_id"), table_name="exercise_sessions")
    op.drop_index(op.f("ix_exercise_sessions_org_id"), table_name="exercise_sessions")
    op.drop_table("exercise_sessions")
    op.drop_index(
        "uq_consents_active", table_name="consents", postgresql_where=sa.text("revoked_at IS NULL")
    )
    op.drop_index(op.f("ix_consents_org_id"), table_name="consents")
    op.drop_table("consents")
    op.drop_index(
        "uq_coach_assignments_active",
        table_name="coach_assignments",
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_index(op.f("ix_coach_assignments_org_id"), table_name="coach_assignments")
    op.drop_index(op.f("ix_coach_assignments_member_id"), table_name="coach_assignments")
    op.drop_index(op.f("ix_coach_assignments_coach_id"), table_name="coach_assignments")
    op.drop_table("coach_assignments")
    op.drop_index(op.f("ix_auth_sessions_user_id"), table_name="auth_sessions")
    op.drop_index(op.f("ix_auth_sessions_org_id"), table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index(op.f("ix_audit_events_org_id"), table_name="audit_events")
    op.drop_index("ix_audit_events_org_at", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("users")
    op.drop_table("organizations")
    # ### end Alembic commands ###
    op.execute("DROP FUNCTION IF EXISTS app_org()")
    op.execute("DROP FUNCTION IF EXISTS app_user()")
