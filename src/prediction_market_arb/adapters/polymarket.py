"""Polymarket adapter with defensive REST polling and mock fallback."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

import httpx

from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.config import Settings
from prediction_market_arb.constants import POLYMARKET
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.utils.time import utc_now

logger = logging.getLogger(__name__)


class PolymarketAdapter(MarketDataAdapter):
    """Read-only Polymarket API adapter."""

    name = POLYMARKET
    endpoint = "https://gamma-api.polymarket.com/markets"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def fetch_markets(self, limit: int) -> list[NormalizedMarket]:
        if self.settings.adapter_mock_mode:
            return self._mock_markets(limit)

        retries = self.settings.http_max_retries + 1
        for attempt in range(1, retries + 1):
            try:
                with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
                    response = client.get(self.endpoint, params={"active": "true", "limit": limit})
                    response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, list):
                    logger.warning("Unexpected Polymarket payload shape, using mock fallback")
                    return self._mock_markets(limit)
                return [
                    self._map_market(item)
                    for item in payload[:limit]
                    if isinstance(item, dict)
                ]
            except Exception as exc:  # noqa: BLE001
                logger.warning("Polymarket fetch attempt %s failed: %s", attempt, exc)
        logger.error("Polymarket endpoint unavailable; returning mock markets")
        return self._mock_markets(limit)

    def _map_market(self, raw: dict[str, Any]) -> NormalizedMarket:
        close_time = _parse_dt(raw.get("endDate") or raw.get("close_time"))
        yes_ask = _safe_float(raw.get("bestAsk"))
        no_ask = _safe_float(raw.get("bestNoAsk"))
        if no_ask is None and yes_ask is not None:
            no_ask = max(0.0, min(1.0, 1.0 - yes_ask))
        return NormalizedMarket(
            platform=self.name,
            market_id=str(raw.get("id", "unknown")),
            event_id=str(raw.get("eventId")) if raw.get("eventId") else None,
            title=str(raw.get("question", raw.get("title", "Untitled market"))),
            subtitle=raw.get("subtitle"),
            description=raw.get("description"),
            rules_text=raw.get("rules"),
            url=_build_polymarket_url(raw),
            category=raw.get("category"),
            status=str(raw.get("active", "unknown")),
            close_time=close_time,
            resolve_time=_parse_dt(raw.get("resolve_time")),
            best_yes_bid=_safe_float(raw.get("bestBid")),
            best_yes_ask=yes_ask,
            best_no_bid=_safe_float(raw.get("bestNoBid")),
            best_no_ask=no_ask,
            yes_depth=_safe_float_required(raw.get("liquidityNum"), 0.0),
            no_depth=_safe_float_required(raw.get("liquidityNum"), 0.0),
            fee_model=FeeModel(platform=self.name, fee_bps=self.settings.default_fee_bps),
            raw_payload=raw,
            fetched_at=utc_now(),
        )

    def _mock_markets(self, limit: int) -> list[NormalizedMarket]:
        now = utc_now()
        sample: list[dict[str, Any]] = [
            {
                "id": "poly-1",
                "question": "Will US CPI be above 3.0% in Dec 2026?",
                "category": "economy",
                "bestAsk": 0.44,
                "bestBid": 0.43,
                "liquidityNum": 140,
                "active": "open",
                "endDate": now.replace(month=12, day=29, hour=22, minute=0, second=0).isoformat(),
            },
            {
                "id": "poly-2",
                "question": "Will Team A win the 2026 championship?",
                "category": "sports",
                "bestAsk": 0.61,
                "bestBid": 0.59,
                "liquidityNum": 15,
                "active": "open",
                "endDate": now.replace(month=11, day=30, hour=21, minute=0, second=0).isoformat(),
            },
        ]
        return [self._map_market(row) for row in sample[:limit]]


def _safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_float_required(value: Any, default: float = 0.0) -> float:
    parsed = _safe_float(value, default=default)
    return parsed if parsed is not None else default


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        text = value.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _build_polymarket_url(raw: dict[str, Any]) -> str | None:
    """Build best-effort Polymarket web URL from payload fields."""

    direct = raw.get("url")
    if isinstance(direct, str) and direct:
        return direct

    slug = raw.get("slug") or raw.get("market_slug")
    if isinstance(slug, str) and slug:
        return f"https://polymarket.com/market/{slug}"

    event_slug = raw.get("eventSlug")
    events = raw.get("events")
    if isinstance(events, list) and events and isinstance(events[0], dict):
        event_slug = events[0].get("slug") or event_slug
    if isinstance(event_slug, str) and event_slug:
        return f"https://polymarket.com/event/{event_slug}"

    market_id = raw.get("id")
    if market_id is not None:
        return f"https://polymarket.com/search?q={quote_plus(str(market_id))}"

    question = raw.get("question") or raw.get("title")
    if isinstance(question, str) and question:
        return f"https://polymarket.com/search?q={quote_plus(question)}"

    return None
