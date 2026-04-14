from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.engine.filters import filter_candidates, filter_candidates_with_diagnostics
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


def test_filter_candidates_allows_rules_polarity_backup_path() -> None:
    candidate = MatchCandidate(
        market_a=_market("polymarket", "a"),
        market_b=_market("kalshi", "b"),
        explanation=MatchExplanation(
            score=0.78,
            signals={
                "title_fuzzy": 0.61,
                "entity_overlap": 0.01,
                "threshold_match": 0.1,
                "close_time_proximity": 0.2,
                "rules_consistency": 0.8,
                "polarity_match": 0.9,
            },
            warnings=[],
        ),
        manual_review_recommended=False,
    )

    rows = filter_candidates([candidate], threshold=0.7, strict_mode=False, strict_threshold=0.95)
    assert len(rows) == 1


def test_filter_diagnostics_splits_low_score_vs_implausible() -> None:
    plausible = MatchCandidate(
        market_a=_market("polymarket", "a"),
        market_b=_market("kalshi", "b"),
        explanation=MatchExplanation(
            score=0.8,
            signals={
                "title_fuzzy": 0.8,
                "entity_overlap": 0.3,
                "close_time_proximity": 1.0,
            },
            warnings=[],
        ),
        manual_review_recommended=False,
    )
    low_score = plausible.model_copy(update={"explanation": plausible.explanation.model_copy(update={"score": 0.2})})
    implausible = plausible.model_copy(
        update={
            "explanation": plausible.explanation.model_copy(
                update={
                    "signals": {
                        "title_fuzzy": 0.2,
                        "entity_overlap": 0.0,
                        "close_time_proximity": 0.1,
                    }
                }
            )
        }
    )

    rows, diagnostics = filter_candidates_with_diagnostics(
        [plausible, low_score, implausible],
        threshold=0.5,
        strict_mode=False,
        strict_threshold=0.95,
    )

    assert len(rows) == 1
    assert diagnostics.rejected_low_score == 1
    assert diagnostics.rejected_implausible == 1