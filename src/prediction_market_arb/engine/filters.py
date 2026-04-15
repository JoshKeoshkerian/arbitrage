"""Filtering helpers for conservative safety defaults."""

from __future__ import annotations

from dataclasses import dataclass

from prediction_market_arb.matching.parser import parse_market_features
from prediction_market_arb.models.market import NormalizedMarket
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


HARD_TOPIC_STOPWORDS = {
    "will",
    "who",
    "which",
    "win",
    "wins",
    "the",
    "a",
    "an",
    "for",
    "of",
    "in",
    "on",
    "to",
    "and",
    "or",
    "us",
    "u",
    "s",
    "election",
    "presidential",
    "nomination",
    "party",
    "democratic",
    "republican",
    "governor",
    "market",
}


def _domain(market: NormalizedMarket) -> str | None:
    """Coarse domain classification for hard mismatch rejection."""

    text = " ".join(
        part.lower()
        for part in [market.title, market.subtitle, market.description, market.rules_text]
        if part
    )
    if any(k in text for k in ["fifa", "world cup", "nba", "nhl", "nfl", "mlb", "finals"]):
        return "sports"
    if any(
        k in text
        for k in [
            "election",
            "nomination",
            "presidential",
            "governor",
            "senate",
            "house",
            "district",
            "party",
            "race",
            "democrat",
            "republican",
        ]
    ):
        return "politics"
    return None


def _topic_overlap_ok(left: NormalizedMarket, right: NormalizedMarket) -> bool:
    """Hard semantic gate requiring shared informative topic tokens."""

    lt = {
        t
        for t in parse_market_features(left).tokens
        if t not in HARD_TOPIC_STOPWORDS and len(t) >= 3 and not t.isdigit()
    }
    rt = {
        t
        for t in parse_market_features(right).tokens
        if t not in HARD_TOPIC_STOPWORDS and len(t) >= 3 and not t.isdigit()
    }
    # If either side is sparse, don't over-block.
    if len(lt) < 2 or len(rt) < 2:
        return True
    return len(lt & rt) >= 1


def _event_family(market: NormalizedMarket) -> str | None:
    """Return coarse event family used to reject cross-event pairings."""

    text = " ".join(
        part.lower()
        for part in [market.title, market.subtitle, market.description, market.rules_text]
        if part
    )

    # Nomination vs general election should never be mixed.
    if "democratic presidential nomination" in text:
        return "us_pres_2028_dem_nom"
    if "republican presidential nomination" in text:
        return "us_pres_2028_gop_nom"

    if "which party will win" in text and "2028" in text and "presidential" in text:
        return "us_pres_2028_party_winner"

    if "2028" in text and "presidential" in text and (
        "who will win" in text or "will " in text and " win the 2028" in text
    ):
        return "us_pres_2028_person_winner"

    return None


def _same_event_family(left: NormalizedMarket, right: NormalizedMarket) -> bool:
    """Hard gate: if both markets map to known families, they must match."""

    lf = _event_family(left)
    rf = _event_family(right)
    if lf and rf:
        return lf == rf
    return True


def _market_shape(market: NormalizedMarket) -> str:
    """Classify question shape as candidate-specific or aggregate."""

    title = (market.title or "").strip().lower()
    if title.startswith("will "):
        return "candidate"
    if title.startswith("who will win") or title.startswith("which party will win"):
        return "aggregate"
    return "unknown"


def _is_placeholder_url(url: str | None) -> bool:
    if not url:
        return False
    lower = url.lower()
    return "google.com/search" in lower and "site%3akalshi.com" in lower


def _shape_compatible(left: NormalizedMarket, right: NormalizedMarket) -> bool:
    """Hard gate to avoid candidate vs field-level mismatches."""

    lf = _event_family(left)
    rf = _event_family(right)
    if lf and rf and lf == rf and lf in {
        "us_pres_2028_dem_nom",
        "us_pres_2028_gop_nom",
        "us_pres_2028_person_winner",
    }:
        return _market_shape(left) == _market_shape(right)
    return True


def _is_plausible_match(candidate: MatchCandidate) -> bool:
    """Apply hard semantic gates to avoid obviously unrelated pairings."""

    if _is_placeholder_url(candidate.market_a.url) or _is_placeholder_url(candidate.market_b.url):
        return False
    if not _same_event_family(candidate.market_a, candidate.market_b):
        return False
    left_domain = _domain(candidate.market_a)
    right_domain = _domain(candidate.market_b)
    if left_domain and right_domain and left_domain != right_domain:
        return False
    if not _shape_compatible(candidate.market_a, candidate.market_b):
        return False
    if not _topic_overlap_ok(candidate.market_a, candidate.market_b):
        return False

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
