"""기관, 사용자, 역할, 담당 배정, 초대, 로그인 세션.

이름과 이메일은 `users`에만 있다.
운동 기록은 `memberships.subject_id`(가명 ID)로만 연결한다(SPEC 9.1).
"""

import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.columns import CreatedAt, OptTimestamp, OrgId, Timestamp, UuidPk, ref
from app.core.db import Base

ROLES = ("member", "coach", "admin")
USER_STATUSES = ("active", "disabled", "deletion_requested")


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[UuidPk]
    name: Mapped[str] = mapped_column(Text)
    external_llm_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    retention_days: Mapped[int] = mapped_column(Integer, server_default=text("365"))
    created_at: Mapped[CreatedAt]

    __table_args__ = (
        CheckConstraint("retention_days BETWEEN 30 AND 3650", name="retention_range"),
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[UuidPk]
    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    created_at: Mapped[CreatedAt]

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'disabled', 'deletion_requested')", name="status_values"
        ),
        CheckConstraint("email = lower(email)", name="email_lower"),
    )


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    # R1은 한 사람이 한 기관에만 속한다(ADR 0003).
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    role: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), unique=True, default=uuid.uuid4
    )
    created_at: Mapped[CreatedAt]

    __table_args__ = (CheckConstraint("role IN ('member', 'coach', 'admin')", name="role_values"),)


class CoachAssignment(Base):
    __tablename__ = "coach_assignments"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    coach_id: Mapped[uuid.UUID] = ref("users")
    member_id: Mapped[uuid.UUID] = ref("users")
    started_at: Mapped[CreatedAt]
    ended_at: Mapped[OptTimestamp]

    __table_args__ = (
        # 같은 코치·회원의 진행 중 배정은 하나만
        Index(
            "uq_coach_assignments_active",
            "coach_id",
            "member_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    invited_by: Mapped[uuid.UUID] = ref("users")
    expires_at: Mapped[Timestamp]
    accepted_at: Mapped[OptTimestamp]
    created_at: Mapped[CreatedAt]

    __table_args__ = (CheckConstraint("role IN ('member', 'coach', 'admin')", name="role_values"),)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[UuidPk]
    org_id: Mapped[OrgId]
    user_id: Mapped[uuid.UUID] = ref("users")
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    csrf_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[CreatedAt]
    expires_at: Mapped[Timestamp]
    revoked_at: Mapped[OptTimestamp]
