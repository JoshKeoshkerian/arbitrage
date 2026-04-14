from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.engine.filters import filter_candidates
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate, MatchExplanation


def _market(platform: str, market_id: str) -> NormalizedMarket:
    now = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    return NormalizedMarket(
        platform=platform,
        market_id=market_id,
        title="Will US CPI be above 3.0% in Dec 2026?",
        category="economy",
        status="open",
        close_time=now,
        best_yes_ask=0.4,
        best_no_ask=0.6,
        best_yes_bid=0.39,
        best_no_bid=0.59,
        yes_depth=100,
        no_depth=100,
        fee_model=FeeModel(platform=platform, fee_bps=20),
        raw_payload={},
        fetched_at=now,
    )


def test_filter_candidates_rejects_implausible_matches() -> None:
    candidate = MatchCandidate(
        market_a=_market("polymarket", "a"),
        market_b=_market("kalshi", "b"),
        explanation=MatchExplanation(
            score=0.9,
            signals={
                "title_fuzzy": 0.2,
                "entity_overlap": 0.05,
                "threshold_match": 1.0,
                "close_time_proximity": 0.2,
            },
            warnings=[],
        ),
        manual_review_recommended=False,
    )

    rows = filter_candidates([candidate], threshold=0.4, strict_mode=False, strict_threshold=0.95)
    assert rows == []


def test_filter_candidates_keeps_plausible_matches() -> None:
    candidate = MatchCandidate(
        market_a=_market("polymarket", "a"),
        market_b=_market("kalshi", "b"),
        explanation=MatchExplanation(
            score=0.85,
            signals={
                "title_fuzzy": 0.8,
                "entity_overlap": 0.3,
                "threshold_match": 1.0,
                "close_time_proximity": 1.0,
            },
            warnings=[],
        ),
        manual_review_recommended=False,
    )

    rows = filter_candidates([candidate], threshold=0.4, strict_mode=False, strict_threshold=0.95)
    assert len(rows) == 1