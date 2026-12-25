from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.install import InstallId
from app.core.progress import track
from app.features.rechecks import service
from app.features.rechecks.schemas import RecheckRequest, RecheckResult
from app.features.users import service as users_service

router = APIRouter(prefix="/rechecks", tags=["rechecks"])


@router.post("", response_model=RecheckResult, dependencies=[Depends(track)])
async def recheck(body: RecheckRequest, install_id: InstallId, session: AsyncSession = Depends(get_session)):
    await users_service.use_check(session, install_id)
    return await service.recheck(body.model_dump())
