"""What each running check is doing now, so that the extension can show it and cancel it.

The extension names its check in the X-Check-ID header. Without that header nothing is kept, and step(), part() and count() do nothing.
The records live in this process's memory only while the check runs, so this needs a single server process.
"""
import uuid
from collections.abc import AsyncIterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated

from fastapi import Header

from app.core.errors import CancelledError, InvalidInputError, NotFoundError
from app.core.install import InstallId


@dataclass
class Progress:
    install_id: uuid.UUID
    text: str = "Starting"
    done: float = 0  # percent. It never goes down
    end: float = 0  # where the part that is running now ends
    counted_from: float = 0  # where the bar was when the last count() began
    cancelled: bool = False


_running: dict[uuid.UUID, Progress] = {}
# asyncio.to_thread copies this into its thread. A ThreadPoolExecutor doesn't, so only call the functions below outside of one.
_current: ContextVar[Progress | None] = ContextVar("progress", default=None)


async def track(install_id: InstallId, check_id: Annotated[uuid.UUID | None, Header(alias="X-Check-ID")] = None) -> AsyncIterator[None]:
    """A route dependency: keeps the record from the start of the request to its end, also when the check fails."""
    if check_id is None:
        yield
        return
    if check_id in _running:
        raise InvalidInputError("A check with this ID is already running.")
    _running[check_id] = record = Progress(install_id)
    _current.set(record)
    try:
        yield
    finally:
        del _running[check_id]


def find(check_id: uuid.UUID, install_id: uuid.UUID) -> Progress:
    """Somebody else's check looks the same as one that doesn't exist."""
    record = _running.get(check_id)
    if record is None or record.install_id != install_id:
        raise NotFoundError("This check isn't running.")
    return record


# ---------- what the services call while they work ----------

def stop_if_cancelled() -> None:
    record = _current.get()
    if record and record.cancelled:
        raise CancelledError("The check was cancelled.")


def step(text: str) -> None:
    """Shows what starts now. Raises when the user has cancelled."""
    stop_if_cancelled()
    if record := _current.get():
        record.text = text


def part(end: float) -> None:
    """The part before this one is finished. The next one ends at this percentage."""
    stop_if_cancelled()
    if record := _current.get():
        record.done, record.end = max(record.done, record.end), max(record.end, end)


def count(text: str, n: int, total: int) -> None:
    """step() for work that can be counted: call it with 0 first, then after each finished piece.
    All pieces together fill half of what is left of the part, because a part can hold more than one count."""
    step(f"{text}, {n} of {total}" if n else text)
    if record := _current.get():
        if n == 0:
            record.counted_from = record.done
        else:
            record.done = record.counted_from + (record.end - record.counted_from) / 2 * n / total
