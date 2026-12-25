from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base error. Services raise these; the handler below turns them into HTTP responses."""

    status_code = 500

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidInputError(AppError):
    """The user's input can't be checked (e.g. unreadable screenshot, no claim in it)."""

    status_code = 422


class NotFoundError(AppError):
    status_code = 404


class CancelledError(AppError):
    """The user pressed Cancel. Their extension no longer waits for this answer."""

    status_code = 409


class LimitError(AppError):
    """The user, or everyone together, has used up today's checks."""

    status_code = 429


class UpstreamError(AppError):
    """An outside service (Groq, Google Fact Check, the news sites) failed or replied with bad data."""

    status_code = 502


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": type(exc).__name__, "detail": exc.message})
