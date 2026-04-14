"""Smart cross-platform candidate generation with multi-stage retrieval and blocking.

This module replaces brute-force cross-product pairing with targeted retrieval.
For each market on the source platform, it builds a shortlist of likely related
markets on the target platform using feature-based blocking and indexing.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass

from prediction_market_arb.matching.parser import parse_market_features
from prediction_market_arb.models.market import NormalizedMarket

logger = logging.getLogger(__name__)

# Generic tokens that frequently collide across unrelated political/news markets.
GENERIC_TOKENS = {
    "who",
    "what",
    "when",
    "where",
    "which",
    "next",
    "new",
    "first",
    "last",
    "market",
    "candidate",
    "nominee",
    "winner",
    "win",
    "wins",
    "be",
    "before",
    "after",
    "by",
    "in",
    "on",
}


@dataclass(frozen=True)
class CandidateGenerationStats:
    """Diagnostics for candidate generation process."""

    total_source_markets: int
    total_target_markets: int
    full_cross_product_size: int
    generated_candidates: int
    avg_shortlist_size: float
    candidates_from_token_overlap: int
    candidates_from_year_overlap: int
    candidates_from_threshold_overlap: int
    candidates_from_category_overlap: int


class PlatformIndex:
    """Lightweight inverted indexes for fast candidate retrieval on a platform."""

    def __init__(self, markets: list[NormalizedMarket]) -> None:
        self.markets = {m.market_id: m for m in markets}
        self.id_to_market = self.markets

        # Inverted indexes by feature
        self.token_index: dict[str, list[str]] = defaultdict(list)
        self.year_index: dict[int, list[str]] = defaultdict(list)
        self.threshold_index: dict[float, list[str]] = defaultdict(list)
        self.category_index: dict[str, list[str]] = defaultdict(list)

        # Build indexes
        for market in markets:
            features = parse_market_features(market)

            # Token index
            for token in features.tokens:
                self.token_index[token].append(market.market_id)

            # Year index
            for year in features.years:
                self.year_index[year].append(market.market_id)

            # Threshold index (use first threshold or skip)
            for threshold in features.thresholds:
                self.threshold_index[threshold].append(market.market_id)

            # Category index
            if market.category:
                self.category_index[market.category].append(market.market_id)

    def get_market(self, market_id: str) -> NormalizedMarket | None:
        """Return a market by ID."""
        return self.id_to_market.get(market_id)


def _is_informative_token(token: str) -> bool:
    """Return whether token is useful for semantic retrieval."""

    if token in GENERIC_TOKENS:
        return False
    if len(token) <= 2:
        return False
    # Keep year-like and alpha-numeric anchor terms; drop tiny filler tokens.
    return any(ch.isdigit() for ch in token) or token.isalpha()


def _has_informative_overlap(left_tokens: set[str], right_tokens: set[str]) -> bool:
    """Check if token overlap contains at least one informative anchor token."""

    for token in left_tokens & right_tokens:
        if _is_informative_token(token):
            return True
    return False

def _compute_cheap_score(source: NormalizedMarket, target: NormalizedMarket) -> float:
    """Fast coarse-relevance score for candidate ranking.

    Uses only cheap signals: token overlap, year/threshold/category overlap, close-time distance.
    Not meant to replace full score_match, just for ranking shortlist.
    """

    source_features = parse_market_features(source)
    target_features = parse_market_features(target)

    score = 0.0

    # Token overlap (count shared tokens)
    shared_tokens = source_features.tokens & target_features.tokens
    token_score = len(shared_tokens) / max(len(source_features.tokens), len(target_features.tokens), 1)
    score += token_score * 0.4

    # Year overlap
    if source_features.years & target_features.years:
        score += 0.25
    elif source_features.years and target_features.years:
        # Different years is a penalty
        score -= 0.1

    # Threshold overlap
    if source_features.thresholds and target_features.thresholds:
        thresholds_match = any(
            abs(s - t) < 1.0 for s in source_features.thresholds for t in target_features.thresholds
        )
        if thresholds_match:
            score += 0.2

    # Category match
    if source.category and target.category and source.category == target.category:
        score += 0.15

    # Close-time proximity (very rough)
    if source.close_time and target.close_time:
        distance_hours = abs((source.close_time - target.close_time).total_seconds()) / 3600
        if distance_hours <= 12:
            score += 0.1
        elif distance_hours <= 48:
            score += 0.05

    return max(0.0, min(1.0, score))


def generate_cross_platform_candidates(
    source_markets: list[NormalizedMarket],
    target_markets: list[NormalizedMarket],
    max_candidates_per_market: int = 15,
    min_shared_tokens: int = 1,
    enable_category_blocking: bool = True,
    enable_year_blocking: bool = True,
    enable_threshold_blocking: bool = True,
    max_close_time_distance_hours: float = 168.0,
) -> tuple[list[tuple[NormalizedMarket, NormalizedMarket]], CandidateGenerationStats]:
    """Generate cross-platform candidate pairs using multi-stage retrieval.

    For each market on the source platform, retrieves a shortlist of candidate
    markets on the target platform using feature-based blocking rules.

    Args:
        source_markets: Markets from the source platform.
        target_markets: Markets from the target platform.
        max_candidates_per_market: Maximum shortlist size per source market.
        min_shared_tokens: Minimum token overlap required for retrieval.
        enable_category_blocking: If True, prefer same-category candidates.
        enable_year_blocking: If True, prefer same-year candidates.
        enable_threshold_blocking: If True, prefer candidates with similar thresholds.
        max_close_time_distance_hours: Skip candidates with close times farther apart.

    Returns:
        Tuple of (candidate_pairs, diagnostics_stats).
    """

    if not source_markets or not target_markets:
        return [], CandidateGenerationStats(
            total_source_markets=len(source_markets),
            total_target_markets=len(target_markets),
            full_cross_product_size=0,
            generated_candidates=0,
            avg_shortlist_size=0.0,
            candidates_from_token_overlap=0,
            candidates_from_year_overlap=0,
            candidates_from_threshold_overlap=0,
            candidates_from_category_overlap=0,
        )

    target_index = PlatformIndex(target_markets)
    candidates: list[tuple[NormalizedMarket, NormalizedMarket]] = []

    candidates_from_tokens = 0
    candidates_from_years = 0
    candidates_from_thresholds = 0
    candidates_from_category = 0

    for source in source_markets:
        source_features = parse_market_features(source)
        shortlist: dict[str, float] = {}

        # Stage A: Token-based retrieval (primary)
        if source_features.tokens:
            for token in source_features.tokens:
                for target_id in target_index.token_index.get(token, []):
                    if target_id not in shortlist:
                        shortlist[target_id] = 0.0
                    shortlist[target_id] += 1.0 if _is_informative_token(token) else 0.15

        # Stage B: Year-based blocking (soft prefer, not hard gate)
        if source_features.years and enable_year_blocking:
            year_candidates = set()
            for year in source_features.years:
                year_candidates.update(target_index.year_index.get(year, []))

            # Boost year matches, gently penalize mismatches
            for target_id in shortlist:
                if target_id in year_candidates:
                    shortlist[target_id] += 2.0
                    candidates_from_years += 1
                else:
                    shortlist[target_id] *= 0.8

        # Stage C: Threshold-based retrieval (soft)
        if source_features.thresholds and enable_threshold_blocking:
            for source_threshold in source_features.thresholds:
                for target_threshold, target_ids in target_index.threshold_index.items():
                    if abs(source_threshold - target_threshold) < 1.0:
                        for target_id in target_ids:
                            if target_id not in shortlist:
                                shortlist[target_id] = 0.0
                            shortlist[target_id] += 1.5
                            candidates_from_thresholds += 1

        # Stage D: Category-aware retrieval
        if source.category and enable_category_blocking:
            category_candidates = target_index.category_index.get(source.category, [])
            for target_id in category_candidates:
                if target_id not in shortlist:
                    shortlist[target_id] = 0.0
                shortlist[target_id] += 1.0
                candidates_from_category += 1

        # Filter by minimum token overlap (if retrieval was token-based)
        if source_features.tokens and min_shared_tokens > 0:
            filtered_shortlist = {}
            for target_id in shortlist:
                target = target_index.get_market(target_id)
                if target:
                    target_features = parse_market_features(target)
                    shared_tokens = source_features.tokens & target_features.tokens
                    token_overlap = len(shared_tokens)
                    informative_overlap = _has_informative_overlap(
                        source_features.tokens,
                        target_features.tokens,
                    )
                    has_structural_alignment = bool(
                        source_features.years & target_features.years
                    ) or bool(
                        source_features.thresholds and target_features.thresholds
                    )
                    if token_overlap >= min_shared_tokens:
                        # Reject candidates that only share generic filler words unless
                        # there is stronger year/threshold alignment.
                        if not informative_overlap and not has_structural_alignment:
                            continue
                        filtered_shortlist[target_id] = shortlist[target_id]
                        candidates_from_tokens += 1
            shortlist = filtered_shortlist
        else:
            candidates_from_tokens += len(shortlist)

        # Filter by close-time distance (soft)
        if source.close_time:
            close_time_filtered = {}
            for target_id in shortlist:
                target = target_index.get_market(target_id)
                if target and target.close_time:
                    distance_hours = abs((source.close_time - target.close_time).total_seconds()) / 3600
                    if distance_hours <= max_close_time_distance_hours:
                        close_time_filtered[target_id] = shortlist[target_id]
                elif not (target and target.close_time):
                    close_time_filtered[target_id] = shortlist[target_id]
            shortlist = close_time_filtered

        # Rank by retrieval score plus lightweight pre-score and keep top K.
        ranked: list[tuple[NormalizedMarket, float]] = []
        for target_id, retrieval_score in shortlist.items():
            target_market = target_index.get_market(target_id)
            if target_market is None:
                continue
            cheap_score = _compute_cheap_score(source, target_market)
            ranked.append((target_market, retrieval_score + cheap_score))

        ranked.sort(key=lambda item: item[1], reverse=True)

        for target, _score in ranked[:max_candidates_per_market]:
            candidates.append((source, target))

    # Diagnostics
    avg_shortlist = len(candidates) / len(source_markets) if source_markets else 0.0
    full_cross_product_size = len(source_markets) * len(target_markets)

    stats = CandidateGenerationStats(
        total_source_markets=len(source_markets),
        total_target_markets=len(target_markets),
        full_cross_product_size=full_cross_product_size,
        generated_candidates=len(candidates),
        avg_shortlist_size=avg_shortlist,
        candidates_from_token_overlap=candidates_from_tokens,
        candidates_from_year_overlap=candidates_from_years,
        candidates_from_threshold_overlap=candidates_from_thresholds,
        candidates_from_category_overlap=candidates_from_category,
    )

    logger.info(
        "Candidate generation: full_cross_product=%s generated=%s reduction=%.1f%% avg_shortlist=%.1f",
        full_cross_product_size,
        len(candidates),
        100 * (1 - len(candidates) / max(full_cross_product_size, 1)),
        avg_shortlist,
    )
    logger.info(
        "Retrieval breakdown: token_overlap=%s year_overlap=%s threshold_overlap=%s category_overlap=%s",
        candidates_from_tokens,
        candidates_from_years,
        candidates_from_thresholds,
        candidates_from_category,
    )

    return candidates, stats
