"""Remembers each install's ID and counts its checks per day, so one person can't use up everyone's Groq limit."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import wake_database
from app.core.errors import LimitError
from app.db_models import DailyUsage, User


async def record_user(session: AsyncSession, install_id: uuid.UUID) -> None:
    """Saves a new ID, or notes that a known one was seen again."""
    await wake_database(session)
    await session.execute(insert(User).values(id=install_id)
                          .on_conflict_do_update(index_elements=[User.id], set_={"last_seen_at": func.now()}))
    await session.commit()


async def use_check(session: AsyncSession, install_id: uuid.UUID) -> None:
    """Counts one check before it starts. Raises LimitError when today's checks are used up."""
    await record_user(session, install_id)
    if not settings.daily_limits_on:
        return
    now = datetime.now(UTC)
    wait = f"Try again in {24 - now.hour} hours." if now.hour < 23 else "Try again in an hour."

    total = await session.scalar(select(func.coalesce(func.sum(DailyUsage.checks), 0)).where(DailyUsage.day == now.date()))
    if total >= settings.daily_total_limit:
        raise LimitError(f"Check it has reached today's limit for all users. {wait}")

    # adds 1 only while the user is under the limit, in one statement, so two checks at once can't both slip through
    used = await session.scalar(
        insert(DailyUsage).values(day=now.date(), user_id=install_id, checks=1)
        .on_conflict_do_update(index_elements=[DailyUsage.day, DailyUsage.user_id], set_={"checks": DailyUsage.checks + 1},
                               where=DailyUsage.checks < settings.daily_limit)
        .returning(DailyUsage.checks))
    await session.commit()
    if used is None:
        raise LimitError(f"You've used your {settings.daily_limit} checks for today. {wait}")
