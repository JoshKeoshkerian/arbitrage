"""Market schema models."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class FeeModel(BaseModel):
    """Simple basis-point fee model."""

    platform: str
    fee_bps: int = Field(ge=0, default=0)


class NormalizedMarket(BaseModel):
    """Platform-agnostic binary market representation."""

    platform: str
    market_id: str
    event_id: str | None = None
    title: str
    subtitle: str | None = None
    description: str | None = None
    rules_text: str | None = None
    url: str | None = None
    category: str | None = None
    status: str
    close_time: datetime | None = None
    resolve_time: datetime | None = None
    yes_label: str = "YES"
    no_label: str = "NO"
    best_yes_bid: float | None = None
    best_yes_ask: float | None = None
    best_no_bid: float | None = None
    best_no_ask: float | None = None
    yes_depth: float = 0.0
    no_depth: float = 0.0
    fee_model: FeeModel
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    fetched_at: datetime
