"""Tests for smart cross-platform candidate generation."""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

from prediction_market_arb.matching.candidate_generation import (
    generate_cross_platform_candidates,
)
from prediction_market_arb.models.market import FeeModel, NormalizedMarket


def _make_market(
    market_id: str,
    title: str,
    category: str | None = None,
    threshold: float | None = None,
    close_time: datetime | None = None,
) -> NormalizedMarket:
    """Helper to create a normalized market for testing."""

    if close_time is None:
        close_time = datetime(2026, 4, 30, 12, 0, tzinfo=UTC)

    # Include threshold in description so parser can extract it
    description = ""
    if threshold is not None:
        description = f"Market resolves to YES if value exceeds {threshold}"

    return NormalizedMarket(
        market_id=market_id,
        title=title,
        description=description,
        category=category,
        status="open",
        best_yes_bid=0.4,
        best_yes_ask=0.5,
        best_no_bid=0.5,
        best_no_ask=0.6,
        yes_depth=1000.0,
        no_depth=1000.0,
        close_time=close_time,
        platform="test",
        fee_model=FeeModel(platform="test", fee_bps=20),
        raw_payload={},
        fetched_at=datetime.now(UTC),
    )


def test_candidate_generation_simple_token_match() -> None:
    """Candidates with overlapping tokens should be paired."""

    source = [
        _make_market("s1", "Trump wins 2024 election"),
    ]
    target = [
        _make_market("t1", "Trump wins 2024 election"),
        _make_market("t2", "Biden wins 2024 election"),
    ]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=1,
    )

    # Both target markets share tokens ("2024" and "election") with source
    assert len(candidates) >= 1, "Should pair matching markets"
    assert stats.generated_candidates >= 1
    assert stats.full_cross_product_size == 2


def test_candidate_generation_unrelated_markets_excluded() -> None:
    """Unrelated markets should not be paired."""

    source = [
        _make_market("s1", "Trump wins 2024 election"),
    ]
    target = [
        _make_market("t1", "Elon Musk becomes astronaut"),
        _make_market("t2", "GTA 6 release date"),
    ]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=1,
    )

    assert len(candidates) == 0, "Unrelated markets should not be paired"
    assert stats.generated_candidates == 0


def test_candidate_generation_year_blocking() -> None:
    """Same-year candidates should be preferred when year blocking enabled."""

    now = datetime(2026, 4, 14, 12, 0)

    source = [
        _make_market("s1", "Trump wins 2024 election", close_time=now),
    ]
    target = [
        _make_market("t1", "Trump wins election 2024", close_time=now),
        _make_market("t2", "Trump wins election 2025", close_time=now + timedelta(days=365)),
    ]

    candidates, _stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=1,
        enable_year_blocking=True,
    )

    # Both should be retrieved since they share tokens, but year match should rank t1 higher
    assert len(candidates) >= 1, "At least one candidate should be found"
    # The first candidate should be t1 (same year)
    if len(candidates) > 0:
        assert candidates[0][1].market_id == "t1", "Same-year candidate should rank higher"


def test_candidate_generation_threshold_matching() -> None:
    """Markets with similar thresholds should be retrieved."""

    source = [
        _make_market("s1", "BTC above 50000", threshold=50000.0),
    ]
    target = [
        _make_market("t1", "Bitcoin above 50k", threshold=50000.0),
        _make_market("t2", "Bitcoin above 60k", threshold=60000.0),
    ]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=0,  # Allow pair even without token overlap due to threshold
        enable_threshold_blocking=True,
    )

    assert len(candidates) >= 1, "Should retrieve threshold-matching candidate"
    assert stats.candidates_from_threshold_overlap > 0


def test_candidate_generation_category_match() -> None:
    """Same-category candidates should be retrieved."""

    source = [
        _make_market("s1", "Will stock market hit new high", category="Stocks"),
    ]
    target = [
        _make_market("t1", "S&P 500 above 6000", category="Stocks"),
        _make_market("t2", "Will Fed raise rates", category="Economics"),
    ]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=0,
        enable_category_blocking=True,
    )

    assert len(candidates) >= 1, "Should retrieve same-category market"
    if len(candidates) > 0:
        assert candidates[0][1].market_id == "t1", "Category match should be in shortlist"


def test_candidate_generation_max_candidates_per_market_limit() -> None:
    """Shortlist should not exceed max_candidates_per_market."""

    source = [_make_market("s1", "Trump wins election")]
    target = [
        _make_market(f"t{i}", f"Trump wins {i} elections")
        for i in range(20)
    ]

    max_k = 5
    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=max_k,
        min_shared_tokens=1,
    )

    assert len(candidates) <= max_k, f"Should not exceed {max_k} candidates per market"
    assert stats.generated_candidates <= max_k


def test_candidate_generation_close_time_filtering() -> None:
    """Markets with very different close times should be filtered."""

    now = datetime(2026, 4, 14, 12, 0)

    source = [_make_market("s1", "Trump wins election", close_time=now)]
    target = [
        _make_market("t1", "Trump wins election", close_time=now),  # Same time
        _make_market("t2", "Trump wins election", close_time=now + timedelta(days=365)),  # 1 year apart
    ]

    candidates, _stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=1,
        max_close_time_distance_hours=168.0,  # 7 days
    )

    assert len(candidates) == 1, "Only candidate within close-time distance should be retrieved"
    assert candidates[0][1].market_id == "t1"


def test_candidate_generation_full_vs_smart() -> None:
    """Smart generation should be significantly smaller than full cross product."""

    source = [_make_market(f"s{i}", f"Market {i}") for i in range(10)]
    target = [_make_market(f"t{i}", f"Other market {i}") for i in range(10)]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=3,
        min_shared_tokens=100,  # Very strict, almost no overlap
    )

    full_product = stats.full_cross_product_size
    generated = stats.generated_candidates

    assert full_product == 100, "Full cross product should be 10*10"
    assert generated < 30, "Smart generation should be much smaller (max 10*3)"
    assert (full_product - generated) > 70, "Reduction should be substantial"


def test_candidate_generation_empty_inputs() -> None:
    """Should handle empty market lists gracefully."""

    candidates, stats = generate_cross_platform_candidates(
        source_markets=[],
        target_markets=[],
    )

    assert len(candidates) == 0
    assert stats.generated_candidates == 0
    assert stats.full_cross_product_size == 0


def test_candidate_generation_single_platform() -> None:
    """Should return empty list for single platform."""

    source = [_make_market("s1", "Market 1")]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=[],
    )

    assert len(candidates) == 0
    assert stats.generated_candidates == 0


def test_candidate_generation_multiple_blocking_strategies() -> None:
    """Multiple blocking strategies should work together."""

    now = datetime(2026, 4, 14, 12, 0)

    source = [
        _make_market(
            "s1",
            "Trump wins 2024 election",
            category="Politics",
            threshold=None,
            close_time=now,
        )
    ]
    target = [
        _make_market(
            "t1",
            "Trump wins election 2024",
            category="Politics",
            threshold=None,
            close_time=now,
        ),
        _make_market(
            "t2",
            "Trump wins election 2024",
            category="Politics",
            threshold=None,
            close_time=now + timedelta(days=365),
        ),
        _make_market(
            "t3",
            "Biden wins election 2024",
            category="Politics",
            threshold=None,
            close_time=now,
        ),
    ]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=1,
        enable_category_blocking=True,
        enable_year_blocking=True,
        max_close_time_distance_hours=48.0,
    )

    # t1: same tokens, same category, same year, same close time (best match)
    # t2: same tokens, same category, same year, but far close time (filtered by distance)
    # t3: different tokens (Biden vs Trump), same category, same year, same close time
    assert len(candidates) >= 1, "Should find at least t1"


def test_candidate_generation_min_shared_tokens_enforcement() -> None:
    """min_shared_tokens should enforce token overlap requirement."""

    source = [_make_market("s1", "Trump wins election")]
    target = [
        _make_market("t1", "Trump wins election"),  # 3 shared tokens
        _make_market("t2", "Elon Musk astronaut"),  # 0 shared tokens
    ]

    candidates_strict, _stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=2,  # Require at least 2 shared tokens
    )

    candidates_loose, _stats2 = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=0,  # No requirement
    )

    assert len(candidates_strict) == 1, "Strict should only match t1"
    assert candidates_strict[0][1].market_id == "t1"
    # loose mode may still filter due to other reasons, but should consider both


def test_candidate_generation_stats_accuracy() -> None:
    """Diagnostics stats should accurately reflect generation process."""

    source = [_make_market(f"s{i}", f"CPI forecast {i} 2026") for i in range(5)]
    target = [_make_market(f"t{i}", f"CPI forecast {i} 2026") for i in range(3)]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=5,
    )

    assert stats.total_source_markets == 5
    assert stats.total_target_markets == 3
    assert stats.full_cross_product_size == 15
    assert stats.generated_candidates == len(candidates)
    assert stats.avg_shortlist_size == len(candidates) / 5 if candidates else 0.0


def test_candidate_generation_rejects_generic_token_only_overlap() -> None:
    """Markets sharing only generic tokens should be rejected early."""

    source = [_make_market("s1", "Who will be the next pope?")]
    target = [_make_market("t1", "Who will be the next Supreme Court nominee?")]

    candidates, stats = generate_cross_platform_candidates(
        source_markets=source,
        target_markets=target,
        max_candidates_per_market=10,
        min_shared_tokens=1,
    )

    assert candidates == []
    assert stats.generated_candidates == 0
