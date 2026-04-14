"""Semantic checks that favor false negatives over false positives."""

from __future__ import annotations

from prediction_market_arb.models.market import NormalizedMarket


def polarity_match(left: NormalizedMarket, right: NormalizedMarket) -> float:
    """Estimate semantic polarity consistency between two binary markets."""

    left_yes = left.yes_label.lower()
    right_yes = right.yes_label.lower()
    if left_yes == right_yes:
        return 1.0
    if {left_yes, right_yes} == {"yes", "no"}:
        return 0.0
    return 0.6


def rules_consistency(left: NormalizedMarket, right: NormalizedMarket) -> float:
    """Conservative text consistency check for rule text."""

    ltxt = (left.rules_text or "").lower()
    rtxt = (right.rules_text or "").lower()
    if not ltxt or not rtxt:
        return 0.6
    contradiction_markers = ["opposite", "inverse", "unless", "except"]
    if any(marker in ltxt and marker not in rtxt for marker in contradiction_markers):
        return 0.2
    if any(marker in rtxt and marker not in ltxt for marker in contradiction_markers):
        return 0.2
    return 0.9
