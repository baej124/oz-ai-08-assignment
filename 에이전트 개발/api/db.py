"""SQLModel 테이블 (SPEC 10)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Field, Session, SQLModel, create_engine, select


def utcnow() -> datetime:
    """현재 UTC 시각."""
    return datetime.now(UTC)


class User(SQLModel, table=True):
    """계정."""

    __tablename__ = "users"
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    password_hash: str
    role: str  # admin | viewer


class Robot(SQLModel, table=True):
    """로봇."""

    __tablename__ = "robots"
    id: str = Field(primary_key=True)
    name: str
    dock_slot: int
    created_at: datetime = Field(default_factory=utcnow)


class Telemetry(SQLModel, table=True):
    """1초에 1행으로 줄여 저장한 위치·배터리·상태."""

    __tablename__ = "telemetry"
    id: int | None = Field(default=None, primary_key=True)
    robot_id: str = Field(index=True)
    t: float
    x: float
    y: float
    yaw: float
    battery: float
    mode: str
    created_at: datetime = Field(default_factory=utcnow, index=True)


class Command(SQLModel, table=True):
    """원격 명령."""

    __tablename__ = "commands"
    id: str = Field(primary_key=True)
    robot_id: str = Field(index=True)
    user_id: int | None = None
    action: str
    target_json: str | None = None
    status: str  # pending | accepted | rejected | completed | timeout
    reason: str | None = None
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)


class Log(SQLModel, table=True):
    """작업 로그."""

    __tablename__ = "logs"
    id: int | None = Field(default=None, primary_key=True)
    robot_id: str | None = Field(default=None, index=True)
    kind: str = Field(index=True)  # mode | command | battery | anomaly | connection | system
    level: str = Field(index=True)  # info | warning | danger
    message: str
    data_json: str | None = None
    created_at: datetime = Field(default_factory=utcnow, index=True)


class Anomaly(SQLModel, table=True):
    """이상 이벤트."""

    __tablename__ = "anomalies"
    id: int | None = Field(default=None, primary_key=True)
    robot_id: str = Field(index=True)
    opened_at: datetime = Field(default_factory=utcnow, index=True)
    closed_at: datetime | None = None
    peak_anomaly: float = 0.0
    peak_fall_prob: float = 0.0
    fault_class: str | None = None
    fault_confidence: float | None = None
    suspect_joint: str | None = None
    evidence_json: str | None = None
    fell: bool = False


def make_engine(url: str):
    """엔진을 만든다. SQLite면 폴더를 만들고 WAL을 켠다."""
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _pragma(conn, _record) -> None:  # noqa: ANN001
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

    SQLModel.metadata.create_all(engine)
    return engine


def upsert_user(session: Session, username: str, password_hash: str, role: str) -> User:
    """계정을 만들거나 비밀번호 해시와 권한을 갱신한다."""
    user = session.exec(select(User).where(User.username == username)).first()
    if user is None:
        user = User(username=username, password_hash=password_hash, role=role)
    else:
        user.password_hash = password_hash
        user.role = role
    session.add(user)
    session.commit()
    session.refresh(user)
    return user
