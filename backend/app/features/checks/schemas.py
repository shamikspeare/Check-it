import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class CheckRequest(BaseModel):
    claim: str = Field(min_length=10, max_length=3000)
    news: Literal["latest", "old"] = "latest"  # old: the first reports of the story, then the latest ones


class SourceOut(BaseModel):
    outlet: str
    title: str
    url: str
    published: date | None
    verdict: Literal["support", "refute", "neutral"]
    passage: str  # the article's own sentence behind the verdict. Neutral: the part closest to the fact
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
    timeline: bool = False  # True = sentences copied from the articles, oldest first (old news)


class SlantOut(BaseModel):
    words: str  # the text's own words
    side: Literal["left", "right"]  # the side they help
    gap: Literal["louder", "one_sided", "unbacked", "against"]  # how they differ from what the articles say
    sentence: str | None  # the article's sentence to compare them with. None = no article says it
    outlet: str | None


class MeterOut(BaseModel):
    score: float  # -1 far left .. +1 far right
    label: str
    note: str
    slants: list[SlantOut]  # what the score is made of


class ArticleOut(BaseModel):
    url: str
    title: str
    outlet: str
    published: date | None


class ClaimVote(BaseModel):
    outlet: str
    url: str
    published: date | None = None  # an outlet with several articles votes with its latest one. None on checks saved before this was kept
    verdict: Literal["support", "refute", "neutral"]
    passage: str


class ClaimOut(BaseModel):
    text: str  # links: copied word for word from the article. Other checks: one short fact from the claim
    main: bool  # the main claim counts twice in the overall scores
    truth: float | None  # None = unverified: no source supports or refutes it (links need 2)
    confidence: float
    votes: list[ClaimVote]


class WordingSource(BaseModel):
    outlet: str
    quote: str
    compare: Literal["softened", "exaggerated", "fair", "cant_tell"]  # the article's wording next to this quote
    counted: bool  # False = the quote states guilt that no source backs up


class WordingItem(BaseModel):
    subject: str
    article_quote: str
    label: Literal["softened", "exaggerated", "fair", "cant_judge"]
    agree: int  # how many sources back the label
    mentions: int  # how many sources describe the same subject
    basis: str | None  # quote showing a conviction, charge or official statement
    sources: list[WordingSource]


class KeyFact(BaseModel):
    text: str
    outlets: list[str]  # sources that report it
    status: Literal["included", "missing", "contradicted"]


class FramingOut(BaseModel):
    score: float | None  # 0..1, None = can't judge
    label: Literal["Straight", "Somewhat slanted", "Heavily slanted", "Can't judge"]
    wording: float | None
    completeness: float | None
    note: str
    items: list[WordingItem]
    key_facts: list[KeyFact]
    dropped: list[DroppedFact]  # what the LLM wrote that failed the code checks


class CheckResult(BaseModel):
    id: uuid.UUID
    input_type: Literal["text", "screenshot", "link", "voice"]
    raw_text: str | None  # everything OCR read (screenshots), the article text (links) or the transcript (voice)
    claim: str
    fact: str
    opinion: str | None
    query: str
    truth: float | None  # None = not enough evidence
    confidence: float
    political: bool
    meter: MeterOut | None  # None when it isn't political, or no article was found to compare with
    summary: SummaryOut
    article: ArticleOut | None  # links only, like framing
    claims: list[ClaimOut] | None  # None on checks saved before facts were judged one by one
    framing: FramingOut | None
    factchecks: list[FactCheckOut]
    sources: list[SourceOut]
    took_seconds: float
    created_at: datetime
