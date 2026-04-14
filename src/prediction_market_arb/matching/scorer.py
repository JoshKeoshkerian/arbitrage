"""Market equivalence scoring."""

from __future__ import annotations

from prediction_market_arb.matching.fuzzy import fuzzy_title_score
from prediction_market_arb.matching.parser import close_time_distance_hours, parse_market_features
from prediction_market_arb.matching.semantic_rules import polarity_match, rules_consistency
from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate, MatchExplanation
from prediction_market_arb.utils.text import jaccard_overlap


def _numeric_similarity(left_values: set[float], right_values: set[float]) -> float:
    """Return a soft similarity score for two threshold sets."""

    if not left_values and not right_values:
        return 1.0
    if not left_values or not right_values:
        return 0.0

    best = 0.0
    for left in left_values:
        for right in right_values:
            diff = abs(left - right)
            tolerance = max(2.0, 0.05 * max(abs(left), abs(right), 1.0))
            similarity = max(0.0, 1.0 - diff / tolerance)
            if similarity > best:
                best = similarity
    return best


def score_match(left: NormalizedMarket, right: NormalizedMarket) -> MatchCandidate:
    """Compute weighted confidence score and explanation for a market pair."""

    lf = parse_market_features(left)
    rf = parse_market_features(right)

    title = fuzzy_title_score(left.title, right.title)
    entity_overlap = jaccard_overlap(lf.tokens, rf.tokens)
    threshold_match = _numeric_similarity(lf.thresholds, rf.thresholds)
    # Missing year overlap should be a weak negative, not a near-failure on its own.
    year_match = 1.0 if lf.years & rf.years else 0.4
    category_match = (
        1.0
        if left.category and right.category and left.category == right.category
        else 0.5
    )
    polarity = polarity_match(left, right)
    rules = rules_consistency(left, right)

    distance = close_time_distance_hours(left.close_time, right.close_time)
    if distance is None:
        close_time_score = 0.5
    elif distance <= 12:
        close_time_score = 1.0
    elif distance <= 48:
        close_time_score = 0.7
    elif distance <= 7 * 24:
        close_time_score = 0.35
    else:
        close_time_score = 0.15

    signals = {
        "title_fuzzy": title,
        "entity_overlap": entity_overlap,
        "threshold_match": threshold_match,
        "date_match": year_match,
        "category_overlap": category_match,
        "polarity_match": polarity,
        "rules_consistency": rules,
        "close_time_proximity": close_time_score,
    }

    weights = {
        "title_fuzzy": 0.22,
        "entity_overlap": 0.16,
        "threshold_match": 0.14,
        "date_match": 0.12,
        "category_overlap": 0.08,
        "polarity_match": 0.1,
        "rules_consistency": 0.1,
        "close_time_proximity": 0.08,
    }
    score = sum(signals[key] * weights[key] for key in signals)

    warnings: list[str] = []
    penalty = 0.0
    # Penalties are intentionally moderate because weak signals are already represented
    # in the weighted score above; this avoids compounding strictness twice.
    if threshold_match == 0.0:
        warnings.append("Thresholds do not match")
        penalty += 0.08
    if close_time_score <= 0.15:
        warnings.append("Close times are far apart")
        penalty += 0.05
    if polarity < 0.5:
        warnings.append("Potential polarity mismatch")
        penalty += 0.08
    if rules < 0.5:
        warnings.append("Rules text may contradict")
        penalty += 0.08

    score = max(0.0, min(1.0, score - penalty))
    manual_review = 0.75 <= score < 0.9 or bool(warnings)
    explanation = MatchExplanation(score=score, signals=signals, warnings=warnings)
    return MatchCandidate(
        market_a=left,
        market_b=right,
        explanation=explanation,
        manual_review_recommended=manual_review,
    )
