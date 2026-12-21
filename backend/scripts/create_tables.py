"""One-off: create the Neon tables from app/db_models.py.
Run from backend/:  python -m scripts.create_tables
"""
import asyncio

from app.core.db import engine
from app.db_models import Base


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print("tables ready:", ", ".join(Base.metadata.tables))


asyncio.run(main())
