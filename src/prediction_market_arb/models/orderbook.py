"""Orderbook model snippets."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TopOfBook(BaseModel):
    """Top-level executable prices and size."""

    yes_ask: float | None = Field(default=None, ge=0.0, le=1.0)
    no_ask: float | None = Field(default=None, ge=0.0, le=1.0)
    yes_bid: float | None = Field(default=None, ge=0.0, le=1.0)
    no_bid: float | None = Field(default=None, ge=0.0, le=1.0)
    yes_depth: float = Field(default=0.0, ge=0.0)
    no_depth: float = Field(default=0.0, ge=0.0)
