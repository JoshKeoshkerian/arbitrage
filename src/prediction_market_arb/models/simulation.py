"""Paper trading simulation models."""

from __future__ import annotations

from pydantic import BaseModel

from prediction_market_arb.models.opportunity import ArbitrageOpportunity


class PaperTradeResult(BaseModel):
    """Result from simulation of opportunity execution."""

    opportunity: ArbitrageOpportunity
    filled_yes_leg: bool
    filled_no_leg: bool
    complete: bool
    expected_pnl: float
