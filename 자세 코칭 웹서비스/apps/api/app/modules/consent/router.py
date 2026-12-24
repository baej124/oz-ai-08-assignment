"""회원 동의 경로(SPEC 10: POST·DELETE /me/consents/{type})."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import MemberPrincipal, client_ip
from app.core.db import get_db
from app.modules.consent import service

Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
router = APIRouter(prefix="/me/consents", tags=["consents"])


class GrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_version: str = Field(min_length=1, max_length=40)


class ConsentItem(BaseModel):
    type: service.ConsentType
    document_version: str
    granted_at: datetime


class DocumentVersions(BaseModel):
    required: list[service.ConsentType]
    versions: dict[Literal["service", "health", "external_llm", "improvement"], str]


@router.get("", response_model=DocumentVersions)
async def document_versions(p: MemberPrincipal) -> DocumentVersions:
    """동의 화면이 보여 줄 문서 판과 필수 동의 목록"""
    return DocumentVersions(
        required=list(service.REQUIRED), versions=dict(service.DOCUMENT_VERSIONS)
    )


@router.post("/{type}", response_model=ConsentItem)
async def grant(
    p: MemberPrincipal,
    type: service.ConsentType,
    body: GrantIn,
    request: Request,
    response: Response,
    db: Db,
) -> ConsentItem:
    item, created = await service.grant(db, p, type, body.document_version, client_ip(request))
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return ConsentItem.model_validate(item)


@router.delete("/{type}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke(p: MemberPrincipal, type: service.ConsentType, request: Request, db: Db) -> None:
    await service.revoke(db, p, type, client_ip(request))
