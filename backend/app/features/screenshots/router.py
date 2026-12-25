from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.install import InstallId
from app.core.progress import track
from app.features.checks.schemas import CheckResult
from app.features.screenshots import service
from app.features.users import service as users_service

router = APIRouter(prefix="/screenshots", tags=["screenshots"])


@router.post("", response_model=CheckResult, dependencies=[Depends(track)])
async def check_screenshot(install_id: InstallId, image: UploadFile = File(...), session: AsyncSession = Depends(get_session)):
    await users_service.use_check(session, install_id)
    return await service.check_screenshot(await image.read(service.MAX_IMAGE_BYTES + 1))  # +1 byte so oversize is detected
