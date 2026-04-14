"""Entity and feature extraction from market text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.utils.text import token_set


@dataclass(frozen=True)
class ParsedFeatures:
    """Features used by matcher scoring."""

    tokens: set[str]
    years: set[int]
    percentages: set[float]
    thresholds: set[float]


def parse_market_features(market: NormalizedMarket) -> ParsedFeatures:
    """Extract tokens and numeric signals from market title/description."""

    text = " ".join(
        filter(None, [market.title, market.subtitle, market.description, market.rules_text])
    )
    tokens = token_set(text)
    years = {int(y) for y in re.findall(r"\b(20\d{2})\b", text)}
    percentages = {float(p) for p in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)}
    thresholds = set(percentages)
    thresholds.update(
        float(v)
        for v in re.findall(r"\b(\d+(?:\.\d+)?)\b", text)
        if float(v) < 1000
    )
    return ParsedFeatures(
        tokens=tokens,
        years=years,
        percentages=percentages,
        thresholds=thresholds,
    )


def close_time_distance_hours(left: datetime | None, right: datetime | None) -> float | None:
    """Absolute close-time distance in hours."""

    if left is None or right is None:
        return None
    return abs((left - right).total_seconds()) / 3600.0
