"""Alert sink interfaces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from urllib.parse import quote_plus

from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.models.opportunity import ArbitrageOpportunity


class AlertSink(ABC):
    """Output destination for opportunities."""

    @abstractmethod
    def send(self, opportunity: ArbitrageOpportunity) -> None:
        """Send one arbitrage opportunity alert."""


def market_link(market: NormalizedMarket) -> str:
    """Return best-effort deep link for a normalized market."""

    if market.url:
        return market.url

    raw = market.raw_payload
    if market.platform == "polymarket":
        slug = raw.get("slug") or raw.get("market_slug")
        if isinstance(slug, str) and slug:
            return f"https://polymarket.com/market/{slug}"
        event_slug = raw.get("eventSlug")
        if isinstance(event_slug, str) and event_slug:
            return f"https://polymarket.com/event/{event_slug}"
        query = market.title or market.market_id
        if query:
            return f"https://polymarket.com/search?q={quote_plus(query)}"
        return "https://polymarket.com"

    if market.platform == "kalshi":
        ticker = market.market_id
        if ticker:
            return f"https://www.google.com/search?q={quote_plus('site:kalshi.com ' + ticker)}"
        event_ticker = raw.get("event_ticker")
        if isinstance(event_ticker, str) and event_ticker:
            return (
                "https://www.google.com/search?q="
                f"{quote_plus('site:kalshi.com ' + event_ticker)}"
            )
        if market.title:
            return f"https://www.google.com/search?q={quote_plus('site:kalshi.com ' + market.title)}"
        return "https://kalshi.com/markets"

    return ""
