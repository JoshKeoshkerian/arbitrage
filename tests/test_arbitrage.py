from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.engine.arbitrage import (
    FeeModelCalculator,
    evaluate_complement_arb,
    fee_adjusted_unit_cost,
    gross_unit_cost,
    net_edge_percentage,
    net_unit_profit,
)
from prediction_market_arb.engine.paper_trader import simulate_opportunity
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
