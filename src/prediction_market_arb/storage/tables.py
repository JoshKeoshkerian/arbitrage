"""SQLAlchemy ORM table definitions."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """ORM declarative base."""


class ScannerRun(Base):
    __tablename__ = "scanner_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(50))


class RawSnapshot(Base):
    __tablename__ = "raw_market_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    market_id: Mapped[str] = mapped_column(String(128), index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payload_json: Mapped[str] = mapped_column(Text)


class NormalizedMarketRow(Base):
    __tablename__ = "normalized_markets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    market_id: Mapped[str] = mapped_column(String(128), index=True)
    title: Mapped[str] = mapped_column(String(500))
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(50))
    best_yes_ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_no_ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    yes_depth: Mapped[float] = mapped_column(Float)
    no_depth: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class MatchCandidateRow(Base):
    __tablename__ = "match_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    market_a_platform: Mapped[str] = mapped_column(String(32))
    market_a_id: Mapped[str] = mapped_column(String(128))
    market_b_platform: Mapped[str] = mapped_column(String(32))
    market_b_id: Mapped[str] = mapped_column(String(128))
    confidence_score: Mapped[float] = mapped_column(Float)
    explanation_json: Mapped[str] = mapped_column(Text)


class OpportunityRow(Base):
    __tablename__ = "arbitrage_opportunities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    buy_yes_on_platform: Mapped[str] = mapped_column(String(32))
    buy_no_on_platform: Mapped[str] = mapped_column(String(32))
    net_edge_percentage: Mapped[float] = mapped_column(Float)
    unit_profit: Mapped[float] = mapped_column(Float)
    max_size_estimate: Mapped[float] = mapped_column(Float)
    confidence_score: Mapped[float] = mapped_column(Float)
    warnings: Mapped[str] = mapped_column(Text)


class PaperTradeRow(Base):
    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(Integer)
    complete: Mapped[int] = mapped_column(Integer)
    expected_pnl: Mapped[float] = mapped_column(Float)
