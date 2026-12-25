from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.install import InstallId
from app.core.progress import track
from app.features.checks.schemas import CheckResult
from app.features.voice import service
from app.features.users import service as users_service

router = APIRouter(prefix="/voice", tags=["voice"])


@router.post("", response_model=CheckResult, dependencies=[Depends(track)])
async def check_voice(install_id: InstallId, audio: UploadFile = File(...), session: AsyncSession = Depends(get_session)):
    await users_service.use_check(session, install_id)
    return await service.check_voice(await audio.read(service.MAX_AUDIO_BYTES + 1))  # +1 byte so oversize is detected
