"""운동 구성에 코치 메모(SPEC 5.2 C4)

Revision ID: 0002
Revises: 0001

- 메모는 운동 구성의 판(version)마다 하나다. 구성을 바꿀 때 함께 저장되고 이전 판의 메모도 남는다.
- 200자 이하. 금지 표현 검사는 서버가 저장 전에 한다(app.core.wording).
- 열 추가만 하므로 행 수준 보안과 권한은 0001 그대로다.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("programs", sa.Column("note", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_programs_note_length"), "programs", "char_length(note) <= 200"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_programs_note_length"), "programs", type_="check")
    op.drop_column("programs", "note")
