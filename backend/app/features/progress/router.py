"""Following and cancelling a check that is running now. The checks keep the records themselves, in app/core/progress.py."""
import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.core import progress
from app.core.install import InstallId

router = APIRouter(prefix="/progress", tags=["progress"])


class ProgressOut(BaseModel):
    text: str
    done: int  # percent


@router.get("/{check_id}", response_model=ProgressOut)
async def get_progress(check_id: uuid.UUID, install_id: InstallId):
    record = progress.find(check_id, install_id)
    return {"text": record.text, "done": int(record.done)}


@router.delete("/{check_id}", status_code=204)
async def cancel(check_id: uuid.UUID, install_id: InstallId) -> None:
    """The check stops at its next step. What it is doing now, such as one request to Groq, is still finished."""
    progress.find(check_id, install_id).cancelled = True
