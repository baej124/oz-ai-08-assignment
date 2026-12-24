"""시연 데이터: 가상 기관 2곳과 역할별 계정(PLAN P3).

    docker compose run --rm api python -m app.seed

- 실제 사람이 아니다. 이메일은 쓸 수 없는 예약 도메인(.invalid)을 쓴다.
- 비밀번호는 LBC_DEMO_PASSWORD에서 읽는다. 출력하지 않는다.
- 소유자 계정(LBC_MIGRATION_DATABASE_URL)으로 넣는다. 이미 있으면 건너뛴다.
"""

import os
import sys
import uuid
from dataclasses import dataclass, field

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.consent.models import Consent
from app.modules.consent.service import DOCUMENT_VERSIONS
from app.modules.identity.models import CoachAssignment, Membership, Organization, User

DEMO_ORGS = {"a": "가상 기관 A (시연)", "b": "가상 기관 B (시연)"}
# (이메일 앞부분, 이름, 역할)
DEMO_PEOPLE = (
    ("admin", "시연 관리자", "admin"),
    ("coach", "시연 코치", "coach"),
    ("member1", "시연 회원 1", "member"),
    ("member2", "시연 회원 2", "member"),
)


def demo_email(local: str, org_key: str) -> str:
    return f"{local}.{org_key}@demo.invalid"


@dataclass
class DemoOrg:
    org_id: uuid.UUID
    users: dict[str, uuid.UUID] = field(default_factory=dict)
    subjects: dict[str, uuid.UUID] = field(default_factory=dict)


def seed(db: Session, password: str) -> dict[str, DemoOrg]:
    password_hash = hash_password(password)
    out: dict[str, DemoOrg] = {}
    for key, org_name in DEMO_ORGS.items():
        org = db.scalar(select(Organization).where(Organization.name == org_name))
        if org is None:
            org = Organization(id=uuid.uuid4(), name=org_name)
            db.add(org)
            db.flush()
        demo = DemoOrg(org.id)
        for local, name, role in DEMO_PEOPLE:
            email = demo_email(local, key)
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(
                    id=uuid.uuid4(),
                    email=email,
                    name=f"{name} {key.upper()}",
                    password_hash=password_hash,
                )
                db.add(user)
                db.flush()
                db.add(
                    Membership(org_id=org.id, user_id=user.id, role=role, subject_id=uuid.uuid4())
                )
                db.flush()
            m = db.scalar(select(Membership).where(Membership.user_id == user.id))
            demo.users[local] = user.id
            if m is not None:
                demo.subjects[local] = m.subject_id
        # 코치 → 회원 1 배정, 회원 1은 필수 동의 완료, 회원 2는 동의 전
        if (
            db.scalar(
                select(CoachAssignment).where(CoachAssignment.member_id == demo.users["member1"])
            )
            is None
        ):
            db.add(
                CoachAssignment(
                    org_id=org.id, coach_id=demo.users["coach"], member_id=demo.users["member1"]
                )
            )
        if db.scalar(select(Consent).where(Consent.user_id == demo.users["member1"])) is None:
            for t in ("service", "health"):
                db.add(
                    Consent(
                        org_id=org.id,
                        user_id=demo.users["member1"],
                        type=t,
                        document_version=DOCUMENT_VERSIONS[t],
                    )
                )
        db.flush()
        out[key] = demo
    return out


def main() -> int:
    url = os.environ.get("LBC_MIGRATION_DATABASE_URL")
    password = os.environ.get("LBC_DEMO_PASSWORD")
    if not url or not password:
        print("LBC_MIGRATION_DATABASE_URL과 LBC_DEMO_PASSWORD를 설정하세요.", file=sys.stderr)
        return 2
    engine = create_engine(url)
    with Session(engine) as db, db.begin():
        orgs = seed(db, password)
    engine.dispose()
    for key, demo in orgs.items():
        print(f"{DEMO_ORGS[key]}: " + ", ".join(demo_email(local, key) for local in demo.users))
    print("비밀번호는 LBC_DEMO_PASSWORD 값입니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
