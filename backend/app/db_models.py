import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Check(Base):
    __tablename__ = "checks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)

    claim: Mapped[str] = mapped_column(Text)
    fact: Mapped[str] = mapped_column(Text)
    opinion: Mapped[str | None] = mapped_column(Text)
    query: Mapped[str] = mapped_column(String(200))

    truth: Mapped[float | None] = mapped_column(Float)  # None = not enough evidence
    confidence: Mapped[float] = mapped_column(Float)
    topic: Mapped[str] = mapped_column(String(50))
    politics_score: Mapped[float] = mapped_column(Float)
    political: Mapped[bool]

    meter_score: Mapped[float | None] = mapped_column(Float)  # -1 far left .. +1 far right
    meter_label: Mapped[str | None] = mapped_column(String(20))
    meter_details: Mapped[dict | None] = mapped_column(JSONB)  # signals, note, closest outlets, loaded phrases

    summary: Mapped[dict] = mapped_column(JSONB)  # {"facts": [...], "dropped": [...]}
    factchecks: Mapped[list] = mapped_column(JSONB)  # Google professional fact-checks
    took_seconds: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    sources: Mapped[list["Source"]] = relationship(back_populates="check", cascade="all, delete-orphan")


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    check_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("checks.id", ondelete="CASCADE"), index=True)

    outlet: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    published: Mapped[date | None]
    verdict: Mapped[str] = mapped_column(String(10))  # support / refute / neutral
    passage: Mapped[str] = mapped_column(Text)
    headline_only: Mapped[bool]  # full text was blocked, judged on headline + description

    check: Mapped[Check] = relationship(back_populates="sources")
