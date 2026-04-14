"""Kalshi adapter with defensive REST polling and mock fallback."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

import httpx

from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.config import Settings
from prediction_market_arb.constants import KALSHI
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.utils.time import utc_now

logger = logging.getLogger(__name__)


class KalshiAdapter(MarketDataAdapter):
    """Read-only Kalshi API adapter."""

    name = KALSHI
    endpoint = "https://api.elections.kalshi.com/trade-api/v2/markets"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def fetch_markets(self, limit: int) -> list[NormalizedMarket]:
        if self.settings.adapter_mock_mode:
            return self._mock_markets(limit)

        retries = self.settings.http_max_retries + 1
        for attempt in range(1, retries + 1):
            try:
                with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
                    response = client.get(self.endpoint, params={"status": "open", "limit": limit})
                    response.raise_for_status()
                payload = response.json()
                rows = payload.get("markets") if isinstance(payload, dict) else None
                if not isinstance(rows, list):
                    logger.warning("Unexpected Kalshi payload shape, using mock fallback")
                    return self._mock_markets(limit)
                return [self._map_market(item) for item in rows[:limit] if isinstance(item, dict)]
            except Exception as exc:  # noqa: BLE001
                logger.warning("Kalshi fetch attempt %s failed: %s", attempt, exc)
        logger.error("Kalshi endpoint unavailable; returning mock markets")
        return self._mock_markets(limit)

    def _map_market(self, raw: dict[str, Any]) -> NormalizedMarket:
        yes_ask = _cents_to_prob(raw.get("yes_ask"))
        no_ask = _cents_to_prob(raw.get("no_ask"))
        return NormalizedMarket(
            platform=self.name,
            market_id=str(raw.get("ticker", raw.get("id", "unknown"))),
            event_id=str(raw.get("event_ticker")) if raw.get("event_ticker") else None,
            title=str(raw.get("title", "Untitled market")),
            subtitle=raw.get("subtitle"),
            description=raw.get("description"),
            rules_text=raw.get("rules_primary"),
            url=_build_kalshi_url(raw),
            category=raw.get("category"),
            status=str(raw.get("status", "unknown")),
            close_time=_parse_dt(raw.get("close_time")),
            resolve_time=_parse_dt(raw.get("settlement_time")),
            best_yes_bid=_cents_to_prob(raw.get("yes_bid")),
            best_yes_ask=yes_ask,
            best_no_bid=_cents_to_prob(raw.get("no_bid")),
            best_no_ask=no_ask,
            yes_depth=_safe_float(raw.get("yes_ask_size"), 0.0),
            no_depth=_safe_float(raw.get("no_ask_size"), 0.0),
            fee_model=FeeModel(platform=self.name, fee_bps=self.settings.default_fee_bps),
            raw_payload=raw,
            fetched_at=utc_now(),
        )

    def _mock_markets(self, limit: int) -> list[NormalizedMarket]:
        now = utc_now()
        sample: list[dict[str, Any]] = [
            {
                "ticker": "KXCPIDEC26-3",
                "title": "US CPI above 3.0% in Dec 2026?",
                "category": "economy",
                "yes_ask": 48,
                "yes_bid": 47,
                "no_ask": 54,
                "no_bid": 53,
                "yes_ask_size": 180,
                "no_ask_size": 200,
                "status": "open",
                "close_time": now.replace(
                    month=12, day=29, hour=22, minute=0, second=0
                ).isoformat(),
            },
            {
                "ticker": "K-RAIN-SEA-2026",
                "title": "Will Seattle rainfall exceed 42 inches in 2026?",
                "category": "weather",
                "yes_ask": 38,
                "yes_bid": 36,
                "no_ask": 64,
                "no_bid": 62,
                "yes_ask_size": 30,
                "no_ask_size": 30,
                "status": "open",
                "close_time": now.replace(
                    month=12, day=31, hour=23, minute=0, second=0
                ).isoformat(),
            },
        ]
        return [self._map_market(row) for row in sample[:limit]]


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _cents_to_prob(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value) / 100.0
    except (TypeError, ValueError):
        return None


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


def _build_kalshi_url(raw: dict[str, Any]) -> str | None:
    """Build best-effort Kalshi URL from payload fields."""

    direct = raw.get("market_url") or raw.get("url")
    if isinstance(direct, str) and direct:
        return direct

    ticker = raw.get("ticker") or raw.get("id")
    if isinstance(ticker, str) and ticker:
        return f"https://www.google.com/search?q={quote_plus('site:kalshi.com ' + ticker)}"

    event_ticker = raw.get("event_ticker")
    if isinstance(event_ticker, str) and event_ticker:
        return f"https://www.google.com/search?q={quote_plus('site:kalshi.com ' + event_ticker)}"

    return None
