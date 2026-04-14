"""Paper trading simulation engine."""

from __future__ import annotations

from prediction_market_arb.models.opportunity import ArbitrageOpportunity
from prediction_market_arb.models.simulation import PaperTradeResult


def simulate_opportunity(opp: ArbitrageOpportunity) -> PaperTradeResult:
    """Simulate fill and locked-profit PnL for an arbitrage opportunity."""

    yes_market = (
        opp.candidate.market_a
        if opp.candidate.market_a.platform == opp.buy_yes_on_platform
        else opp.candidate.market_b
    )
    no_market = (
        opp.candidate.market_a
        if opp.candidate.market_a.platform == opp.buy_no_on_platform
        else opp.candidate.market_b
    )

    filled_yes = opp.size <= yes_market.yes_depth
    filled_no = opp.size <= no_market.no_depth
    complete = filled_yes and filled_no
    pnl = opp.breakdown.net_unit_profit * opp.size if complete else 0.0
    return PaperTradeResult(
        opportunity=opp,
        filled_yes_leg=filled_yes,
        filled_no_leg=filled_no,
        complete=complete,
        expected_pnl=pnl,
    )
