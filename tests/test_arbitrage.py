from __future__ import annotations

from datetime import UTC, datetime

import pytest

from prediction_market_arb.engine.arbitrage import (
    FeeModelCalculator,
    evaluate_complement_arb,
    fee_adjusted_unit_cost,
    gross_unit_cost,
    net_edge_percentage,
    net_unit_profit,
)
from prediction_market_arb.engine.paper_trader import simulate_opportunity
from prediction_market_arb.adapters.polymarket import PolymarketAdapter
from prediction_market_arb.adapters.kalshi import KalshiAdapter
from prediction_market_arb.adapters.predictit import PredictItAdapter
from prediction_market_arb.config import Settings
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate, MatchExplanation


def _market(platform: str, market_id: str, yes_ask: float, no_ask: float) -> NormalizedMarket:
    now = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    return NormalizedMarket(
        platform=platform,
        market_id=market_id,
        title="Will US CPI be above 3.0% in Dec 2026?",
        category="economy",
        status="open",
        close_time=now,
        best_yes_ask=yes_ask,
        best_no_ask=no_ask,
        best_yes_bid=yes_ask - 0.01,
        best_no_bid=no_ask - 0.01,
        yes_depth=100,
        no_depth=100,
        fee_model=FeeModel(platform=platform, fee_bps=20),
        raw_payload={},
        fetched_at=now,
    )


def test_arbitrage_math_functions() -> None:
    gross = gross_unit_cost(0.45, 0.50, slippage_bps=10)
    assert gross > 0.95
    adjusted = fee_adjusted_unit_cost(
        yes_leg_cost=0.45,
        no_leg_cost=0.50,
        yes_fee_bps=20,
        no_fee_bps=20,
        fee_calc=FeeModelCalculator(),
    )
    unit = net_unit_profit(adjusted)
    edge = net_edge_percentage(unit, adjusted)
    assert adjusted > gross
    assert edge < 0.1


def test_evaluate_complement_arb_detects_opportunity() -> None:
    left = _market("polymarket", "a", yes_ask=0.42, no_ask=0.62)
    right = _market("kalshi", "b", yes_ask=0.48, no_ask=0.50)
    candidate = MatchCandidate(
        market_a=left,
        market_b=right,
        explanation=MatchExplanation(score=0.95, signals={}, warnings=[]),
        manual_review_recommended=False,
    )
    opps = evaluate_complement_arb(candidate, slippage_bps=0, min_net_edge=0.001)
    assert len(opps) >= 1
    assert any(o.breakdown.net_unit_profit > 0 for o in opps)


def test_evaluate_complement_arb_respects_min_net_unit_profit() -> None:
    left = _market("polymarket", "a", yes_ask=0.49, no_ask=0.56)
    right = _market("kalshi", "b", yes_ask=0.48, no_ask=0.49)
    candidate = MatchCandidate(
        market_a=left,
        market_b=right,
        explanation=MatchExplanation(score=0.95, signals={}, warnings=[]),
        manual_review_recommended=False,
    )

    loose = evaluate_complement_arb(candidate, slippage_bps=0, min_net_edge=0.0, min_net_unit_profit=0.0)
    strict = evaluate_complement_arb(
        candidate,
        slippage_bps=0,
        min_net_edge=0.0,
        min_net_unit_profit=0.03,
    )

    assert loose
    assert strict == []


def test_paper_trader_uses_selected_legs() -> None:
    left = _market("polymarket", "a", yes_ask=0.42, no_ask=0.62)
    right = _market("kalshi", "b", yes_ask=0.48, no_ask=0.50)
    left.yes_depth = 3
    right.no_depth = 2
    candidate = MatchCandidate(
        market_a=left,
        market_b=right,
        explanation=MatchExplanation(score=0.95, signals={}, warnings=[]),
        manual_review_recommended=False,
    )

    opp = evaluate_complement_arb(candidate, slippage_bps=0, min_net_edge=0.001)[0]
    opp.size = 2.5
    result = simulate_opportunity(opp)
    assert result.filled_yes_leg is True
    assert result.filled_no_leg is False
    assert result.complete is False


def test_polymarket_adapter_uses_explicit_no_ask_when_available() -> None:
    settings = Settings(ADAPTER_MOCK_MODE=True)
    adapter = PolymarketAdapter(settings)
    market = adapter._map_market(
        {
            "id": "poly-test",
            "question": "Will US CPI be above 3.0% in Dec 2026?",
            "bestAsk": 0.44,
            "bestNoAsk": 0.58,
            "liquidityNum": 100,
            "active": "open",
        }
    )

    assert market.best_yes_ask == 0.44
    assert market.best_no_ask == 0.58


def test_kalshi_adapter_uses_live_price_and_size_fields() -> None:
    settings = Settings(ADAPTER_MOCK_MODE=True)
    adapter = KalshiAdapter(settings)
    market = adapter._map_market(
        {
            "ticker": "K-TEST",
            "title": "Will test happen?",
            "yes_ask_dollars": "0.21",
            "no_ask_dollars": "0.79",
            "yes_bid_dollars": "0.20",
            "no_bid_dollars": "0.78",
            "yes_ask_size_fp": "5800.00",
            "no_ask_size_fp": "1200.00",
            "status": "active",
        }
    )

    assert market.best_yes_ask == 0.21
    assert market.best_no_ask == 0.79
    assert market.best_yes_bid == 0.2
    assert market.best_no_bid == 0.78
    assert market.yes_depth == 5800.0
    assert market.no_depth == 1200.0


def test_kalshi_adapter_paginates_and_filters_composites(monkeypatch: pytest.MonkeyPatch) -> None:
    from prediction_market_arb.adapters import kalshi as kalshi_module

    class _FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return self._payload

    class _FakeClient:
        calls: list[dict[str, object]] = []

        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def get(self, _endpoint: str, params: dict[str, object]) -> _FakeResponse:
            self.calls.append(dict(params))
            cursor = params.get("cursor")
            if cursor is None:
                return _FakeResponse(
                    {
                        "cursor": "page-2",
                        "markets": [
                            {
                                "ticker": "K-COMPOSITE",
                                "title": "Composite market",
                                "status": "active",
                                "yes_ask_dollars": "0.20",
                                "no_ask_dollars": "0.80",
                                "yes_ask_size_fp": "10.0",
                                "mve_selected_legs": [{"market_ticker": "x"}, {"market_ticker": "y"}],
                            }
                        ],
                    }
                )
            return _FakeResponse(
                {
                    "cursor": None,
                    "markets": [
                        {
                            "ticker": "K-BINARY",
                            "title": "Binary market",
                            "status": "active",
                            "yes_ask_dollars": "0.25",
                            "no_ask_dollars": "0.75",
                            "yes_ask_size_fp": "12.0",
                            "mve_selected_legs": [],
                        }
                    ],
                }
            )

    monkeypatch.setattr(kalshi_module.httpx, "Client", _FakeClient)

    settings = Settings(ADAPTER_MOCK_MODE=False)
    adapter = KalshiAdapter(settings)
    markets = adapter.fetch_markets(5)

    assert len(markets) == 1
    assert markets[0].market_id == "K-BINARY"
    assert _FakeClient.calls[0]["limit"] == 50
    assert any(call.get("cursor") == "page-2" for call in _FakeClient.calls)


def test_predictit_adapter_maps_contract_prices() -> None:
    settings = Settings(ADAPTER_MOCK_MODE=True)
    adapter = PredictItAdapter(settings)
    market = adapter._map_contract(
        {
            "id": 7589,
            "name": "How many House seats will Republicans win in the 2026 midterm election?",
            "shortName": "Republican House Seats won in midterms?",
            "url": "https://www.predictit.org/markets/detail/7589/test",
            "categoryName": "Politics",
        },
        {
            "id": 28361,
            "name": "192 or fewer",
            "status": "Open",
            "bestBuyYesCost": 0.46,
            "bestBuyNoCost": 0.57,
            "bestSellYesCost": 0.43,
            "bestSellNoCost": 0.54,
            "bestBuyYesQuantity": 80,
            "bestBuyNoQuantity": 120,
        },
    )

    assert market.platform == "predictit"
    assert market.market_id == "7589:28361"
    assert market.best_yes_ask == 0.46
    assert market.best_no_ask == 0.57
    assert market.best_yes_bid == 0.43
    assert market.best_no_bid == 0.54
    assert market.yes_depth == 80
    assert market.no_depth == 120
    assert "192 or fewer" in market.title
