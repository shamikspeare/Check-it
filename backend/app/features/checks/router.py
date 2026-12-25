from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.install import InstallId
from app.core.progress import track
from app.features.checks import service
from app.features.checks.schemas import CheckRequest, CheckResult
from app.features.users import service as users_service

router = APIRouter(prefix="/checks", tags=["checks"])


@router.post("", response_model=CheckResult, dependencies=[Depends(track)])
async def create_check(body: CheckRequest, install_id: InstallId, session: AsyncSession = Depends(get_session)):
    await users_service.use_check(session, install_id)
    return await service.create_check(body.claim, old=body.news == "old")
