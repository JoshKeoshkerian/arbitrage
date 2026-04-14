"""Normalization pipeline placeholders."""

from __future__ import annotations

from prediction_market_arb.models.market import NormalizedMarket


def normalize_markets(markets: list[NormalizedMarket]) -> list[NormalizedMarket]:
    """Return normalized markets (already normalized by adapters in MVP)."""

    return markets
