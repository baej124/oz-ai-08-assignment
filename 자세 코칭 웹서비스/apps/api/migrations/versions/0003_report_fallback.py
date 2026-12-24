"""리포트: 템플릿 대체 이유, 작성 주체 값, 세션당 하나(SPEC 12장)

Revision ID: 0003
Revises: 0002

- fallback_reason: 템플릿·고정 문구를 쓴 이유. 템플릿 대체율 지표(SPEC 13장)에 쓴다. 회원에게는
보이지 않는다.
- source: llm, template, fixed(통증 중지 고정 문구)만.
- 세션 하나에 리포트 하나. 같은 요청이 겹쳐도 작업이 두 번 돌지 않게 한다.
- 열과 제약 추가만 하므로 행 수준 보안과 권한은 0001 그대로다.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("fallback_reason", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_reports_source_values"),
        "reports",
        "source IS NULL OR source IN ('llm', 'template', 'fixed')",
    )
    op.create_unique_constraint(op.f("uq_reports_session_id"), "reports", ["session_id"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_reports_session_id"), "reports", type_="unique")
    op.drop_constraint(op.f("ck_reports_source_values"), "reports", type_="check")
    op.drop_column("reports", "fallback_reason")
