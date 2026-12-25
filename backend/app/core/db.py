import asyncio
import logging
from collections.abc import AsyncIterator

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
log = logging.getLogger("uvicorn.error")


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def wake_database(session: AsyncSession) -> None:
    """Opens the session's connection. Neon sleeps when idle and cuts off anyone connecting at that moment, so try once more.
    Nothing has been written yet, so the retry can't save anything twice."""
    try:
        await session.connection()
    except DBAPIError as e:
        log.warning("Couldn't open a database connection (%s). Trying once more.", e.orig)
        await session.rollback()
        await asyncio.sleep(1)
        await session.connection()
