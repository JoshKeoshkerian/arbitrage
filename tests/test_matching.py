from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.matching.scorer import score_match
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.utils.text import normalize_text


def _market(platform: str, market_id: str, title: str, close: datetime) -> NormalizedMarket:
    return NormalizedMarket(
        platform=platform,
        market_id=market_id,
        title=title,
        rules_text="YES if official report is above threshold.",
        category="economy",
        status="open",
        close_time=close,
        best_yes_ask=0.4,
        best_no_ask=0.6,
        best_yes_bid=0.39,
        best_no_bid=0.59,
        yes_depth=100,
        no_depth=100,
        fee_model=FeeModel(platform=platform, fee_bps=20),
        raw_payload={},
        fetched_at=close,
    )


def test_normalize_text() -> None:
    assert normalize_text(" Will CPI > 3.0% in 2026?! ") == "will cpi 3.0% in 2026"


def test_match_score_high_for_equivalent_markets() -> None:
    close = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    left = _market("polymarket", "a", "Will US CPI be above 3.0% in Dec 2026?", close)
    right = _market("kalshi", "b", "US CPI above 3.0% in Dec 2026?", close)

    candidate = score_match(left, right)
    assert candidate.explanation.score > 0.8
    assert candidate.explanation.signals["threshold_match"] == 1.0


def test_match_score_low_for_different_thresholds() -> None:
    close = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    left = _market("polymarket", "a", "Will US CPI be above 3.0% in Dec 2026?", close)
    right = _market("kalshi", "b", "Will US CPI be above 7.0% in Dec 2026?", close)

    candidate = score_match(left, right)
    assert candidate.explanation.score < 0.9
    assert "Thresholds do not match" in candidate.explanation.warnings


def test_match_score_is_gradual_for_nearby_thresholds() -> None:
    close = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    left = _market("polymarket", "a", "Will US CPI be above 3.0% in Dec 2026?", close)
    right = _market("kalshi", "b", "US CPI above 3.2% in Dec 2026?", close)

    candidate = score_match(left, right)
    assert candidate.explanation.score > 0.75
    assert candidate.explanation.signals["threshold_match"] > 0.8


def test_parse_market_thresholds_ignore_year_noise() -> None:
    close = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    left = _market("polymarket", "a", "Will CPI be above 3.0% in Dec 2026?", close)
    right = _market("kalshi", "b", "Will CPI be above 3.0% in Dec 2027?", close)

    candidate = score_match(left, right)
    assert candidate.explanation.signals["threshold_match"] == 1.0
    assert candidate.explanation.score < 1.0
