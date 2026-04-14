"""Filtering helpers for conservative safety defaults."""

from __future__ import annotations

from prediction_market_arb.models.match import MatchCandidate


def filter_candidates(
    candidates: list[MatchCandidate],
    threshold: float,
    strict_mode: bool,
    strict_threshold: float,
    allow_implausible_matches: bool = False,
) -> list[MatchCandidate]:
    """Filter match candidates by confidence and strict mode."""

    target = strict_threshold if strict_mode else threshold
    return [
        c
        for c in candidates
        if c.explanation.score >= target
        and (allow_implausible_matches or _is_plausible_match(c))
    ]


def _is_plausible_match(candidate: MatchCandidate) -> bool:
    """Apply hard semantic gates to avoid obviously unrelated pairings."""

    signals = candidate.explanation.signals
    title = signals.get("title_fuzzy", 0.0)
    entity = signals.get("entity_overlap", 0.0)
    close_time = signals.get("close_time_proximity", 0.0)
    threshold = signals.get("threshold_match", 0.0)

    # Main path: lexical/temporal coherence.
    if title >= 0.55 and entity >= 0.10 and close_time >= 0.5:
        return True

    # Backup path: very high title similarity with compatible numeric threshold.
    if title >= 0.72 and threshold >= 0.5:
        return True

    return False
