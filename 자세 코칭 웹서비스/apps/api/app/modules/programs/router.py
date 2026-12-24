"""회원의 운동 구성 조회(SPEC 10 `GET /me/program`)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import MemberPrincipal
from app.core.db import get_db
from app.modules.programs import service

Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
router = APIRouter(tags=["programs"])


class ProgramItemOut(BaseModel):
    exercise_id: str
    sets: int
    reps: int
    weekdays: list[int] = Field(description="0=월 … 6=일")


class ProgramOut(BaseModel):
    version: int
    created_at: datetime
    note: str | None = Field(description="코치 메모. 없으면 null")
    items: list[ProgramItemOut]


@router.get("/me/program", response_model=ProgramOut | None)
async def my_program(p: MemberPrincipal, db: Db) -> ProgramOut | None:
    program = await service.current_program(db, p)
    return ProgramOut.model_validate(program) if program else None
