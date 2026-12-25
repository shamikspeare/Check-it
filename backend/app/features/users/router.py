from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.install import InstallId
from app.features.users import service

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", status_code=204)
async def record_user(install_id: InstallId, session: AsyncSession = Depends(get_session)) -> None:
    await service.record_user(session, install_id)
