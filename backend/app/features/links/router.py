from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.install import InstallId
from app.core.progress import track
from app.features.checks.schemas import CheckResult
from app.features.links import service
from app.features.links.schemas import LinkRequest
from app.features.users import service as users_service

router = APIRouter(prefix="/links", tags=["links"])


@router.post("", response_model=CheckResult, dependencies=[Depends(track)])
async def check_link(body: LinkRequest, install_id: InstallId, session: AsyncSession = Depends(get_session)):
    await users_service.use_check(session, install_id)
    return await service.check_link(str(body.url))
