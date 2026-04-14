"""Arbitrage opportunity model."""

from __future__ import annotations

from pydantic import BaseModel, Field

from prediction_market_arb.models.match import MatchCandidate


class OpportunityBreakdown(BaseModel):
    """Cost and fee decomposition for a single unit."""

    yes_leg_cost: float
    no_leg_cost: float
    yes_leg_fee: float
    no_leg_fee: float
    total_fees: float
    gross_unit_cost: float
    fee_adjusted_unit_cost: float
    gross_edge: float
    net_unit_profit: float
    net_edge_percentage: float


class ArbitrageOpportunity(BaseModel):
    """Cross-platform complement opportunity."""

    candidate: MatchCandidate
    buy_yes_on_platform: str
    buy_no_on_platform: str
    yes_ask: float
    no_ask: float
    slippage_bps: int
    size: float
    max_size_estimate: float
    breakdown: OpportunityBreakdown
    warnings: list[str] = Field(default_factory=list)
