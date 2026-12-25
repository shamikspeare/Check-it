from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core import ml
from app.core.config import settings  # noqa: F401  (imported first so a missing env var stops the app on boot)
from app.core.db import engine
from app.core.errors import register_error_handlers
from app.features.checks.router import router as checks_router
from app.features.links.router import router as links_router
from app.features.progress.router import router as progress_router
from app.features.rechecks.router import router as rechecks_router
from app.features.screenshots.router import router as screenshots_router
from app.features.users.router import router as users_router
from app.features.voice.router import router as voice_router

WEB_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist" / "website"  # built by npm run build: homepage (/) and tester (/tester.html)


@asynccontextmanager
async def lifespan(_: FastAPI):
    ml.load_models()  # once, before the first request
    yield
    await engine.dispose()


app = FastAPI(title="Check it", lifespan=lifespan)
register_error_handlers(app)
app.include_router(users_router)
app.include_router(checks_router)
app.include_router(screenshots_router)
app.include_router(links_router)
app.include_router(voice_router)
app.include_router(rechecks_router)
app.include_router(progress_router)
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")  # last, so /checks and /docs win
