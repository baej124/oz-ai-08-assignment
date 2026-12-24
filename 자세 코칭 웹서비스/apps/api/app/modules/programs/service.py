"""운동 구성 공개 함수(SPEC 5.2 C3·C4).

- 회원은 자기 운동 구성의 최신 판을 읽는다.
- 담당 코치는 새 판을 저장한다. 이전 판은 지우지 않으므로 그대로 변경 이력이 된다.
- 담당 여부 확인과 감사 기록은 부르는 쪽(코치 주소)이 한다.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError
from app.core.exercises import load_exercises
from app.core.wording import find_forbidden
from app.modules.programs.models import Program, ProgramItem

HISTORY_LIMIT = 20
NOTE_MAX = 200
ITEMS_MAX = 6


@dataclass(frozen=True)
class ItemData:
    exercise_id: str
    sets: int
    reps: int
    weekdays: list[int]


async def _items(db: AsyncSession, program_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Any]]:
    if not program_ids:
        return {}
    rows = (
        await db.scalars(
            select(ProgramItem)
            .where(ProgramItem.program_id.in_(program_ids))
            .order_by(ProgramItem.program_id, ProgramItem.id)
        )
    ).all()
    out: dict[uuid.UUID, list[Any]] = {}
    for i in rows:
        out.setdefault(i.program_id, []).append(i)
    return out


def _out(program: Program, items: list[ProgramItem]) -> dict[str, Any]:
    # 표시 순서는 운동 정의 목록 순서(항목에 순서 열이 없다)
    order = {k: n for n, k in enumerate(load_exercises())}
    items = sorted(items, key=lambda i: (order.get(i.exercise_id, len(order)), i.exercise_id))
    return {
        "version": program.version,
        "created_at": program.created_at,
        "created_by": program.created_by,
        "note": program.note,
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


async def program_history(
    db: AsyncSession, member_id: uuid.UUID, limit: int = HISTORY_LIMIT
) -> list[dict[str, Any]]:
    """최근 판부터. 첫 항목이 지금 운동 구성이다."""
    programs = (
        await db.scalars(
            select(Program)
            .where(Program.member_id == member_id)
            .order_by(Program.version.desc())
            .limit(limit)
        )
    ).all()
    items = await _items(db, [p.id for p in programs])
    return [_out(p, items.get(p.id, [])) for p in programs]


async def current_for_member(db: AsyncSession, member_id: uuid.UUID) -> dict[str, Any] | None:
    history = await program_history(db, member_id, limit=1)
    return history[0] if history else None


async def current_program(db: AsyncSession, p: Principal) -> dict[str, Any] | None:
    """회원의 가장 최근 운동 구성. 없으면 None(회원이 직접 고른다. DESIGN 7.1)."""
    return await current_for_member(db, p.user_id)


def check_note(note: str | None) -> str | None:
    """메모를 다듬고 금지 표현이 있으면 422(SPEC 5.2 C4). 빈 메모는 None"""
    if note is None or not note.strip():
        return None
    note = note.strip()
    if len(note) > NOTE_MAX:
        raise AppError(422, "note_too_long", max=NOTE_MAX)
    found = find_forbidden(note)
    if found:
        raise AppError(422, "forbidden_terms", terms=sorted({f.term for f in found}))
    return note


def check_items(items: list[ItemData]) -> None:
    known = load_exercises()
    if not 1 <= len(items) <= ITEMS_MAX:
        raise AppError(422, "program_items_count", max=ITEMS_MAX)
    ids = [i.exercise_id for i in items]
    if len(set(ids)) != len(ids):
        raise AppError(422, "duplicate_exercise")
    for i in items:
        if i.exercise_id not in known:
            raise AppError(422, "unknown_exercise", exercise_id=i.exercise_id)
        if not i.weekdays or len(set(i.weekdays)) != len(i.weekdays):
            raise AppError(422, "invalid_weekdays", exercise_id=i.exercise_id)


async def save_program(
    db: AsyncSession,
    actor: Principal,
    member_id: uuid.UUID,
    items: list[ItemData],
    note: str | None,
) -> dict[str, Any]:
    """새 판을 만든다. 같은 회원에게 동시에 저장하면 한쪽은 유일 제약으로 409가 된다."""
    check_items(items)
    note = check_note(note)
    last = await db.scalar(select(func.max(Program.version)).where(Program.member_id == member_id))
    program = Program(
        id=uuid.uuid4(),
        org_id=actor.org_id,
        member_id=member_id,
        version=(last or 0) + 1,
        created_by=actor.user_id,
        note=note,
    )
    try:
        async with db.begin_nested():
            db.add(program)
            await db.flush()
    except IntegrityError as exc:
        raise AppError(409, "program_conflict") from exc
    rows = [
        ProgramItem(
            id=uuid.uuid4(),
            org_id=actor.org_id,
            program_id=program.id,
            exercise_id=i.exercise_id,
            sets=i.sets,
            reps=i.reps,
            weekdays=sorted(i.weekdays),
        )
        for i in items
    ]
    db.add_all(rows)
    await db.flush()
    await db.refresh(program)
    return _out(program, rows)
