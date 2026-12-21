import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class CheckRequest(BaseModel):
    claim: str = Field(min_length=10, max_length=3000)


class SourceOut(BaseModel):
    outlet: str
    title: str
    url: str
    published: date | None
    verdict: Literal["support", "refute", "neutral"]
    passage: str  # the chunk DeBERTa judged
    headline_only: bool  # full text was blocked; judged on headline + description


class FactCheckOut(BaseModel):
    publisher: str
    rating: str
    url: str


class SummaryFact(BaseModel):
    text: str
    outlet: str
    date: str


class DroppedFact(BaseModel):
    text: str
    reason: str


class SummaryOut(BaseModel):
    facts: list[SummaryFact]
    dropped: list[DroppedFact]  # facts the LLM wrote that failed the quote/number check


class MeterOut(BaseModel):
    score: float  # -1 far left .. +1 far right
    label: str
    note: str
    sides: list[str]  # which balanced-source sides were found
    signals: dict[str, float | None]
    closest: list[str] = []
    phrases: list[str] = []


class CheckResult(BaseModel):
    id: uuid.UUID
    claim: str
    fact: str
    opinion: str | None
    query: str
    truth: float | None  # None = not enough evidence
    confidence: float
    topic: str
    politics_score: float
    political: bool
    meter: MeterOut | None
    summary: SummaryOut
    factchecks: list[FactCheckOut]
    sources: list[SourceOut]
    took_seconds: float
    created_at: datetime


class CheckListItem(BaseModel):
    id: uuid.UUID
    claim: str
    truth: float | None
    confidence: float
    political: bool
    created_at: datetime
