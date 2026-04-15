"""Kalshi adapter with defensive REST polling and mock fallback."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

import httpx

import base64
import time
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key


from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.config import Settings
from prediction_market_arb.constants import KALSHI
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.utils.time import utc_now

logger = logging.getLogger(__name__)


def _client_get(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any],
    headers: dict[str, str],
) -> httpx.Response:
    """Issue GET while tolerating test doubles that don't accept `headers=`."""

    if headers:
        try:
            return client.get(url, params=params, headers=headers)
        except TypeError as exc:
            if "unexpected keyword argument 'headers'" not in str(exc):
                raise
    return client.get(url, params=params)


def _rate_limit_backoff_seconds(exc: Exception, attempt: int) -> float | None:
    """Return backoff delay for HTTP 429s, honoring Retry-After when provided."""

    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        retry_after = exc.response.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), 0.25)
            except ValueError:
                pass
        # bounded exponential backoff: 0.5, 1.0, 2.0, 4.0...
        return min(0.5 * (2 ** max(attempt - 1, 0)), 8.0)
    return None


class KalshiAdapter(MarketDataAdapter):
    """Read-only Kalshi API adapter."""

    name = KALSHI
    endpoint = "https://api.elections.kalshi.com/trade-api/v2/markets"
    events_endpoint = "https://api.elections.kalshi.com/trade-api/v2/events"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings


    def _get_auth_headers(self, path: str) -> dict[str, str]:
        if not getattr(self.settings, 'kalshi_api_key_id', None) or not getattr(self.settings, 'kalshi_private_key_path', None):
            return {}
        try:
            with open(self.settings.kalshi_private_key_path, "rb") as f:
                priv_key = load_pem_private_key(f.read(), password=None)
            ts = str(int(time.time() * 1000))
            msg = (ts + "GET" + path).encode("utf-8")
            sig = priv_key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
            return {
                "KALSHI-ACCESS-KEY": self.settings.kalshi_api_key_id,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode("utf-8"),
                "KALSHI-ACCESS-TIMESTAMP": ts
            }
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning(f"Failed to generate Kalshi V2 auth headers: {exc}")
            return {}

    def fetch_markets(self, limit: int) -> list[NormalizedMarket]:
        if self.settings.adapter_mock_mode:
            return self._mock_markets(limit)

        try:
            event_markets = self._fetch_from_events(limit)
            if event_markets:
                return event_markets
        except Exception as exc:  # noqa: BLE001
            logger.warning("Kalshi event-driven fetch failed, falling back to open-book path: %s", exc)

        return self._fetch_from_open_book(limit)

    def _fetch_from_events(self, limit: int) -> list[NormalizedMarket]:
        """Fetch open events, then resolve event-specific markets.

        This path yields simple single-market contracts in practice, unlike the
        generic open-book markets endpoint which is currently composite-heavy.
        """

        retries = self.settings.http_max_retries + 1
        collected: list[NormalizedMarket] = []
        max_event_pages = 2
        max_event_tickers = min(self.settings.kalshi_max_event_tickers_per_cycle, limit)
        per_ticker_limit = self.settings.kalshi_event_market_limit_per_ticker
        max_consecutive_rate_limits = self.settings.kalshi_max_consecutive_rate_limits
        consecutive_rate_limits = 0
        tickers_seen = 0

        with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
            cursor: str | None = None
            pages_seen = 0
            while len(collected) < limit and pages_seen < max_event_pages:
                pages_seen += 1
                event_params: dict[str, Any] = {"status": "open", "limit": 50}
                if cursor:
                    event_params["cursor"] = cursor

                events_payload: dict[str, Any] | None = None
                for attempt in range(1, retries + 1):
                    try:
                        response = _client_get(
                            client,
                            self.events_endpoint,
                            params=event_params,
                            headers=self._get_auth_headers("/trade-api/v2/events"),
                        )
                        response.raise_for_status()
                        body = response.json()
                        if not isinstance(body, dict):
                            logger.warning("Unexpected Kalshi events payload shape; returning collected live markets")
                            return collected
                        events_payload = body
                        break
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Kalshi events fetch attempt %s failed: %s", attempt, exc)
                        backoff_seconds = _rate_limit_backoff_seconds(exc, attempt)
                        if backoff_seconds is not None and attempt < retries:
                            time.sleep(backoff_seconds)
                        if attempt == retries:
                            return collected

                if events_payload is None:
                    break

                events = events_payload.get("events")
                if not isinstance(events, list):
                    return collected

                for event in events:
                    if not isinstance(event, dict):
                        continue
                    event_ticker = event.get("event_ticker")
                    if not isinstance(event_ticker, str) or not event_ticker:
                        continue
                    if tickers_seen >= max_event_tickers:
                        logger.info(
                            "Kalshi event fetch capped at %s tickers for this cycle",
                            max_event_tickers,
                        )
                        return collected
                    tickers_seen += 1

                    market_payload: dict[str, Any] | None = None
                    for attempt in range(1, retries + 1):
                        try:
                            market_response = _client_get(
                                client,
                                self.endpoint,
                                params={"event_ticker": event_ticker, "limit": per_ticker_limit},
                                headers=self._get_auth_headers("/trade-api/v2/markets"),
                            )
                            market_response.raise_for_status()
                            market_body = market_response.json()
                            if not isinstance(market_body, dict):
                                break
                            market_payload = market_body
                            consecutive_rate_limits = 0
                            import time
                            time.sleep(0.1) # prevent 429
                            break
                        except Exception as exc:  # noqa: BLE001
                            logger.warning(
                                "Kalshi event market fetch attempt %s failed for %s: %s",
                                attempt,
                                event_ticker,
                                exc,
                            )
                            backoff_seconds = _rate_limit_backoff_seconds(exc, attempt)
                            if backoff_seconds is not None:
                                consecutive_rate_limits += 1
                                if consecutive_rate_limits >= max_consecutive_rate_limits:
                                    logger.warning(
                                        "Kalshi event fetch stopping early after %s consecutive rate limits",
                                        consecutive_rate_limits,
                                    )
                                    return collected
                                if attempt < retries:
                                    time.sleep(backoff_seconds)
                            if attempt == retries:
                                market_payload = None

                    if not market_payload:
                        continue

                    rows = market_payload.get("markets")
                    if not isinstance(rows, list):
                        continue

                    for item in rows:
                        if not isinstance(item, dict):
                            continue
                        if not _is_binary_compatible(item):
                            continue
                        collected.append(self._map_market(item))
                        if len(collected) >= limit:
                            break
                    if len(collected) >= limit:
                        break

                cursor = (
                    events_payload.get("cursor") if isinstance(events_payload.get("cursor"), str) else None
                )
                if not cursor or not events:
                    break

        return collected

    def _fetch_from_open_book(self, limit: int) -> list[NormalizedMarket]:
        """Fallback path for legacy open-book polling."""

        retries = self.settings.http_max_retries + 1
        collected: list[NormalizedMarket] = []
        max_pages = 3

        with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
            cursor: str | None = None
            pages_seen = 0
            while len(collected) < limit and pages_seen < max_pages:
                pages_seen += 1
                params: dict[str, Any] = {"status": "open", "limit": 50}
                if cursor:
                    params["cursor"] = cursor

                payload: dict[str, Any] | None = None
                for attempt in range(1, retries + 1):
                    try:
                        response = _client_get(
                            client,
                            self.endpoint,
                            params=params,
                            headers=self._get_auth_headers("/trade-api/v2/markets"),
                        )
                        response.raise_for_status()
                        body = response.json()
                        if not isinstance(body, dict):
                            logger.warning("Unexpected Kalshi payload shape; returning collected live markets")
                            return collected
                        payload = body
                        break
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Kalshi fetch attempt %s failed: %s", attempt, exc)
                        backoff_seconds = _rate_limit_backoff_seconds(exc, attempt)
                        if backoff_seconds is not None and attempt < retries:
                            time.sleep(backoff_seconds)
                        if attempt == retries:
                            if collected:
                                logger.warning(
                                    "Kalshi fetch interrupted after %s live markets; returning partial results",
                                    len(collected),
                                )
                                return collected
                            logger.error("Kalshi endpoint unavailable; returning no markets")
                            return []

                if payload is None:
                    break

                rows = payload.get("markets")
                if not isinstance(rows, list):
                    logger.warning("Unexpected Kalshi market list; returning collected live markets")
                    return collected

                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    if not _is_binary_compatible(item):
                        continue
                    collected.append(self._map_market(item))
                    if len(collected) >= limit:
                        break

                cursor = payload.get("cursor") if isinstance(payload.get("cursor"), str) else None
                if not cursor or not rows:
                    break

        return collected

    def _map_market(self, raw: dict[str, Any]) -> NormalizedMarket:
        yes_ask = _safe_float(raw.get("yes_ask_dollars"))
        if yes_ask is None:
            yes_ask = _cents_to_prob(raw.get("yes_ask"))

        no_ask = _safe_float(raw.get("no_ask_dollars"))
        if no_ask is None:
            no_ask = _cents_to_prob(raw.get("no_ask"))

        yes_bid = _safe_float(raw.get("yes_bid_dollars"))
        if yes_bid is None:
            yes_bid = _cents_to_prob(raw.get("yes_bid"))

        no_bid = _safe_float(raw.get("no_bid_dollars"))
        if no_bid is None:
            no_bid = _cents_to_prob(raw.get("no_bid"))

        yes_depth = _safe_float(raw.get("yes_ask_size_fp"), 0.0)
        if yes_depth == 0.0:
            yes_depth = _safe_float(raw.get("yes_bid_size_fp"), 0.0)

        no_depth = _safe_float(raw.get("no_ask_size_fp"), 0.0)
        if no_depth == 0.0:
            no_depth = _safe_float(raw.get("no_bid_size_fp"), 0.0)
        if no_depth == 0.0:
            no_depth = yes_depth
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
            best_yes_bid=yes_bid,
            best_yes_ask=yes_ask,
            best_no_bid=no_bid,
            best_no_ask=no_ask,
            yes_depth=yes_depth,
            no_depth=no_depth,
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


def _is_binary_compatible(raw: dict[str, Any]) -> bool:
    """Return True when the payload looks like a simple binary market.

    The current Kalshi open-book feed is dominated by multi-leg markets; this
    filter keeps the scanner focused on contracts that can be compared to a
    single binary market on another venue.
    """

    legs = raw.get("mve_selected_legs") or []
    return len(legs) <= 1
