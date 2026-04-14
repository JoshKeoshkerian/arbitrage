"""Money and price helpers for decimal-safe arithmetic."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def q2(value: float | Decimal) -> Decimal:
    """Round monetary value to cents."""

    d = value if isinstance(value, Decimal) else Decimal(str(value))
    return d.quantize(CENT, rounding=ROUND_HALF_UP)
