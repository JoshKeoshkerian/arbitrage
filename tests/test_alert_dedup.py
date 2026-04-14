from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.alerts.base import AlertSink
from prediction_market_arb.alerts.dedup import DedupingAlertSink
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate, MatchExplanation
from prediction_market_arb.models.opportunity import ArbitrageOpportunity, OpportunityBreakdown


class _CaptureSink(AlertSink):
    def __init__(self) -> None:
        self.count = 0

    def send(self, opportunity: ArbitrageOpportunity) -> None:
        self.count += 1


def _market(platform: str, market_id: str) -> NormalizedMarket:
    now = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    return NormalizedMarket(
        platform=platform,
        market_id=market_id,
        title="Will US CPI be above 3.0% in Dec 2026?",
        category="economy",
        status="open",
        close_time=now,
        best_yes_ask=0.45,
        best_no_ask=0.55,
        best_yes_bid=0.44,
        best_no_bid=0.54,
        yes_depth=100,
        no_depth=100,
        fee_model=FeeModel(platform=platform, fee_bps=20),
        raw_payload={},
        fetched_at=now,
    )


def _opportunity() -> ArbitrageOpportunity:
    left = _market("kalshi", "a")
    right = _market("predictit", "b")
    candidate = MatchCandidate(
        market_a=left,
        market_b=right,
        explanation=MatchExplanation(score=0.92, signals={}, warnings=[]),
        manual_review_recommended=False,
    )
    return ArbitrageOpportunity(
        candidate=candidate,
        buy_yes_on_platform="kalshi",
        buy_no_on_platform="predictit",
        yes_ask=0.45,
        no_ask=0.55,
        slippage_bps=10,
        size=10,
        max_size_estimate=10,
        breakdown=OpportunityBreakdown(
            yes_leg_cost=0.45,
            no_leg_cost=0.55,
            yes_leg_fee=0.0,
            no_leg_fee=0.0,
            total_fees=0.0,
            gross_unit_cost=1.0,
            fee_adjusted_unit_cost=1.0,
            gross_edge=0.0,
            net_unit_profit=0.0,
            net_edge_percentage=0.0,
        ),
    )


def test_dedup_sink_suppresses_duplicate_within_window() -> None:
    capture = _CaptureSink()
    sink = DedupingAlertSink(capture, window_seconds=3600)
    opp = _opportunity()

    sink.send(opp)
    sink.send(opp)

    assert capture.count == 1
