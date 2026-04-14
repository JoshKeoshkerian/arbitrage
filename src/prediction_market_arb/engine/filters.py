"""Filtering helpers for conservative safety defaults."""

from __future__ import annotations

from dataclasses import dataclass

from prediction_market_arb.models.match import MatchCandidate


@dataclass(frozen=True)
class CandidateFilterDiagnostics:
    """Summary counts for score/plausibility filtering decisions."""

    total_candidates: int
    score_passed: int
    plausible_passed: int
    rejected_low_score: int
    rejected_implausible: int


def filter_candidates(
    candidates: list[MatchCandidate],
    threshold: float,
    strict_mode: bool,
    strict_threshold: float,
    allow_implausible_matches: bool = False,
) -> list[MatchCandidate]:
    """Filter match candidates by confidence and strict mode."""

    filtered, _diagnostics = filter_candidates_with_diagnostics(
        candidates=candidates,
        threshold=threshold,
        strict_mode=strict_mode,
        strict_threshold=strict_threshold,
        allow_implausible_matches=allow_implausible_matches,
    )
    return filtered


def filter_candidates_with_diagnostics(
    candidates: list[MatchCandidate],
    threshold: float,
    strict_mode: bool,
    strict_threshold: float,
    allow_implausible_matches: bool = False,
) -> tuple[list[MatchCandidate], CandidateFilterDiagnostics]:
    """Filter candidates and return summary diagnostics for funnel debugging."""

    target = strict_threshold if strict_mode else threshold
    filtered: list[MatchCandidate] = []
    rejected_low_score = 0
    rejected_implausible = 0
    score_passed = 0

    for candidate in candidates:
        if candidate.explanation.score < target:
            rejected_low_score += 1
            continue

        score_passed += 1
        if allow_implausible_matches or _is_plausible_match(candidate):
            filtered.append(candidate)
            continue

        rejected_implausible += 1

    diagnostics = CandidateFilterDiagnostics(
        total_candidates=len(candidates),
        score_passed=score_passed,
        plausible_passed=len(filtered),
        rejected_low_score=rejected_low_score,
        rejected_implausible=rejected_implausible,
    )
    return filtered, diagnostics


def _is_plausible_match(candidate: MatchCandidate) -> bool:
    """Apply hard semantic gates to avoid obviously unrelated pairings."""

    signals = candidate.explanation.signals
    title = signals.get("title_fuzzy", 0.0)
    entity = signals.get("entity_overlap", 0.0)
    close_time = signals.get("close_time_proximity", 0.0)
    threshold = signals.get("threshold_match", 0.0)
    rules = signals.get("rules_consistency", 0.0)
    polarity = signals.get("polarity_match", 0.0)
    date = signals.get("date_match", 0.0)
    category = signals.get("category_overlap", 0.0)

    # Main path: lexical/temporal coherence with conservative but not brittle cutoffs.
    if title >= 0.50 and entity >= 0.05 and close_time >= 0.30:
        return True

    # Backup path: very high title similarity with compatible numeric threshold.
    if title >= 0.68 and threshold >= 0.5:
        return True

    # Backup path: strong semantic agreement from rules/polarity even with sparse tokens.
    if title >= 0.60 and rules >= 0.70 and polarity >= 0.70:
        return True

    # Backup path: text similarity plus date/category agreement for structurally similar markets.
    if title >= 0.58 and close_time >= 0.30 and (date >= 0.8 or category >= 0.8):
        return True

    return False
