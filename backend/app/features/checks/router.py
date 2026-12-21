import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.features.checks import service
from app.features.checks.schemas import CheckListItem, CheckRequest, CheckResult

router = APIRouter(prefix="/checks", tags=["checks"])


@router.post("", response_model=CheckResult)
async def create_check(body: CheckRequest, session: AsyncSession = Depends(get_session)):
    return await service.create_check(session, body.claim)


@router.get("", response_model=list[CheckListItem])
async def list_checks(limit: int = Query(20, ge=1, le=100), session: AsyncSession = Depends(get_session)):
    return await service.list_checks(session, limit)


@router.get("/{check_id}", response_model=CheckResult)
async def get_check(check_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    return await service.get_check(session, check_id)
