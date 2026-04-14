"""Fuzzy matching signal using rapidfuzz."""

from __future__ import annotations

from rapidfuzz import fuzz

from prediction_market_arb.utils.text import normalize_text


def fuzzy_title_score(left: str, right: str) -> float:
    """Return normalized fuzzy score [0, 1]."""

    return float(fuzz.token_set_ratio(normalize_text(left), normalize_text(right))) / 100.0
