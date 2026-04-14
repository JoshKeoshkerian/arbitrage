"""Filtering helpers for conservative safety defaults."""

from __future__ import annotations

from prediction_market_arb.models.match import MatchCandidate


def filter_candidates(
    candidates: list[MatchCandidate], threshold: float, strict_mode: bool, strict_threshold: float
) -> list[MatchCandidate]:
    """Filter match candidates by confidence and strict mode."""

    target = strict_threshold if strict_mode else threshold
    return [c for c in candidates if c.explanation.score >= target]
