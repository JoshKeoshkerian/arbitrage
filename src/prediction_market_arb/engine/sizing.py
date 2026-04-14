"""Position sizing helpers."""

from __future__ import annotations


def max_size_from_depth(yes_depth: float, no_depth: float) -> float:
    """Maximum cross-leg size constrained by the shallow side."""

    return max(0.0, min(yes_depth, no_depth))


def size_weighted_expected_profit(net_unit_profit: float, size: float) -> float:
    """Expected profit scaling with selected size."""

    return max(0.0, net_unit_profit) * max(0.0, size)
