"""PredictIt adapter with defensive REST polling and optional mock mode."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.config import Settings
from prediction_market_arb.constants import PREDICTIT
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.utils.time import utc_now

logger = logging.getLogger(__name__)


class PredictItAdapter(MarketDataAdapter):
    """Read-only PredictIt API adapter."""

    name = PREDICTIT
    endpoint = "https://www.predictit.org/api/marketdata/all/"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def fetch_markets(self, limit: int) -> list[NormalizedMarket]:
        if self.settings.adapter_mock_mode:
            return self._mock_markets(limit)

        retries = self.settings.http_max_retries + 1
        for attempt in range(1, retries + 1):
            try:
                with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
                    response = client.get(self.endpoint)
                    response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    logger.warning("Unexpected PredictIt payload shape")
                    return []

                markets = payload.get("markets")
                if not isinstance(markets, list):
                    logger.warning("Unexpected PredictIt market list shape")
                    return []

                rows: list[NormalizedMarket] = []
                for market in markets:
                    if not isinstance(market, dict):
                        continue
                    contracts = market.get("contracts")
                    if not isinstance(contracts, list):
                        continue

                    for contract in contracts:
                        if not isinstance(contract, dict):
                            continue
                        if not _is_open_contract(contract):
                            continue
                        mapped = self._map_contract(market, contract)
                        if mapped.best_yes_ask is None or mapped.best_no_ask is None:
                            continue
                        rows.append(mapped)
                        if len(rows) >= limit:
                            return rows

                return rows
            except Exception as exc:  # noqa: BLE001
                logger.warning("PredictIt fetch attempt %s failed: %s", attempt, exc)

        logger.error("PredictIt endpoint unavailable; returning no markets")
        return []

    def _map_contract(self, market: dict[str, Any], contract: dict[str, Any]) -> NormalizedMarket:
        market_name = str(market.get("name", "Untitled market"))
        contract_name = str(contract.get("name", "Untitled contract"))
        if contract_name.lower() in {"yes", "no"} or contract_name == market_name:
            title = market_name
        else:
            title = f"{market_name} - {contract_name}"

        contract_id = contract.get("id", "unknown")
        market_id = market.get("id", "unknown")
        close_time = _parse_dt(contract.get("dateEnd")) or _parse_dt(market.get("dateEnd"))

        base_url = market.get("url")
        url = str(base_url) if isinstance(base_url, str) and base_url else None

        return NormalizedMarket(
            platform=self.name,
            market_id=f"{market_id}:{contract_id}",
            event_id=str(market_id),
            title=title,
            subtitle=market.get("shortName"),
            description=market.get("description"),
            rules_text=market.get("rules"),
            url=url,
            category=market.get("categoryName"),
            status=str(contract.get("status", market.get("status", "unknown"))).lower(),
            close_time=close_time,
            resolve_time=close_time,
            best_yes_bid=_safe_float(contract.get("bestSellYesCost")),
            best_yes_ask=_safe_float(contract.get("bestBuyYesCost")),
            best_no_bid=_safe_float(contract.get("bestSellNoCost")),
            best_no_ask=_safe_float(contract.get("bestBuyNoCost")),
            # The 'all' feed on PredictIt omit quantity. Assume 100 for scanner filtering logic.
            yes_depth=_safe_float_required(contract.get("bestBuyYesQuantity"), 100.0),
            no_depth=_safe_float_required(contract.get("bestBuyNoQuantity"), 100.0),
            fee_model=FeeModel(platform=self.name, fee_bps=self.settings.default_fee_bps),
            raw_payload={"market": market, "contract": contract},
            fetched_at=utc_now(),
        )

    def _mock_markets(self, limit: int) -> list[NormalizedMarket]:
        now = utc_now()
        sample = [
            {
                "id": 7001,
                "name": "Will US CPI be above 3.0% in Dec 2026?",
                "shortName": "US CPI above 3.0%?",
                "url": "https://www.predictit.org/markets/detail/7001/Will-US-CPI-be-above-3-0-in-Dec-2026",
                "contracts": [
                    {
                        "id": 17001,
                        "name": "Yes",
                        "status": "Open",
                        "dateEnd": now.replace(
                            month=12, day=29, hour=22, minute=0, second=0
                        ).isoformat(),
                        "bestBuyYesCost": 0.46,
                        "bestBuyNoCost": 0.56,
                        "bestSellYesCost": 0.44,
                        "bestSellNoCost": 0.54,
                        "bestBuyYesQuantity": 80,
                        "bestBuyNoQuantity": 100,
                    }
                ],
            }
        ]

        rows: list[NormalizedMarket] = []
        for market in sample:
            for contract in market["contracts"]:
                rows.append(self._map_contract(market, contract))
                if len(rows) >= limit:
                    return rows
        return rows


def _is_open_contract(contract: dict[str, Any]) -> bool:
    status = contract.get("status")
    if not isinstance(status, str):
        return True
    return status.lower() == "open"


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
        if value.upper() == "NA":
            return None
        text = value.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None
