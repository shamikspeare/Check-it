from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core import ml
from app.core.config import settings  # noqa: F401  (imported first so a missing env var stops the app on boot)
from app.core.db import engine
from app.core.errors import register_error_handlers
from app.features.checks.router import router as checks_router

WEB_DIR = Path(__file__).resolve().parents[2] / "web"  # Check-it/web: the one-page tester


@asynccontextmanager
async def lifespan(_: FastAPI):
    ml.load_models()  # once, before the first request
    yield
    await engine.dispose()


app = FastAPI(title="Check it", lifespan=lifespan)
register_error_handlers(app)
app.include_router(checks_router)
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")  # last, so /checks and /docs win
