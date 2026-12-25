import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.features.checks.schemas import ArticleOut, ClaimOut, FactCheckOut, SourceOut, SummaryOut


class RecheckRequest(BaseModel):
    """The saved check, sent by the dashboard: the backend keeps no history of its own."""

    input_type: Literal["text", "screenshot", "link", "voice"]
    query: str = Field(min_length=1, max_length=500)
    claims: list[ClaimOut] = Field(min_length=1, max_length=5)  # with the votes counted so far
    article: ArticleOut | None  # links only
    report: list[str] = Field(max_length=100)  # what the user has already been told
    known_urls: list[str] = Field(max_length=1000)  # articles and fact-checks the user already has
    checked_at: AwareDatetime  # the last check or recheck


class RecheckResult(BaseModel):
    id: uuid.UUID
    checked_at: datetime
    truth: float | None  # old and new votes together
    confidence: float
    claims: list[ClaimOut]
    updates: SummaryOut  # what the new articles add
    sources: list[SourceOut]  # new articles only; empty = no new coverage
    factchecks: list[FactCheckOut]  # new ones only
    took_seconds: float
