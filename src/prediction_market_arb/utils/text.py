"""Text normalization utilities."""

from __future__ import annotations

import re
from collections.abc import Iterable

STOPWORDS = {"the", "a", "an", "will", "is", "of", "to", "on", "in"}


def normalize_text(value: str) -> str:
    """Normalize text for matching comparisons."""

    lowered = value.lower().strip()
    lowered = re.sub(r"[^a-z0-9%\.\-\s]", " ", lowered)
    lowered = re.sub(r"\s+", " ", lowered)
    return lowered.strip()


def token_set(value: str) -> set[str]:
    """Get normalized token set excluding common stopwords."""

    return {t for t in normalize_text(value).split() if t and t not in STOPWORDS}


def jaccard_overlap(left: Iterable[str], right: Iterable[str]) -> float:
    """Jaccard overlap between two token sequences."""

    lset, rset = set(left), set(right)
    if not lset and not rset:
        return 1.0
    if not lset or not rset:
        return 0.0
    return len(lset & rset) / len(lset | rset)
