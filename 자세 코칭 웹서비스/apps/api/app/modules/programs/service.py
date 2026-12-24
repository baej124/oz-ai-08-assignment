"""운동 구성 공개 함수(SPEC 5.2 C3).

P4는 회원이 자기 운동 구성을 읽는 것만 한다. 코치가 저장하는 함수(PUT)는 P6에서 만든다.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.modules.programs.models import Program, ProgramItem


async def current_program(db: AsyncSession, p: Principal) -> dict[str, Any] | None:
    """회원의 가장 최근 운동 구성. 없으면 None(회원이 직접 고른다. DESIGN 7.1)."""
    program = await db.scalar(
        select(Program)
        .where(Program.member_id == p.user_id)
        .order_by(Program.version.desc())
        .limit(1)
    )
    if program is None:
        return None
    items = (
        await db.scalars(
            select(ProgramItem).where(ProgramItem.program_id == program.id).order_by(ProgramItem.id)
        )
    ).all()
    return {
        "version": program.version,
        "created_at": program.created_at,
        "items": [
            {
                "exercise_id": i.exercise_id,
                "sets": i.sets,
                "reps": i.reps,
                "weekdays": sorted(i.weekdays),
            }
            for i in items
        ],
    }
