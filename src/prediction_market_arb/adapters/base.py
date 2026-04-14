"""Adapter interface definitions."""

from __future__ import annotations

from abc import ABC, abstractmethod

from prediction_market_arb.models.market import NormalizedMarket


class MarketDataAdapter(ABC):
    """Read-only adapter contract for source markets."""

    name: str

    @abstractmethod
    def fetch_markets(self, limit: int) -> list[NormalizedMarket]:
        """Return active/open normalized markets."""


class FutureExecutionAdapter:
    """Explicitly disabled execution interface for MVP safety."""

    def place_order(self, *_: object, **__: object) -> None:
        """Live order placement is intentionally blocked in MVP."""

        raise NotImplementedError("Live trading is intentionally excluded from this MVP.")
