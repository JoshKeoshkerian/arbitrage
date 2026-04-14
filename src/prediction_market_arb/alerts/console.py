"""Console alert sink."""

from __future__ import annotations

import logging

from prediction_market_arb.alerts.base import AlertSink, market_link
from prediction_market_arb.models.opportunity import ArbitrageOpportunity

logger = logging.getLogger(__name__)


class ConsoleAlertSink(AlertSink):
    """Print opportunities to logs."""

    def send(self, opportunity: ArbitrageOpportunity) -> None:
        left = opportunity.candidate.market_a
        right = opportunity.candidate.market_b
        yes_market = left if left.platform == opportunity.buy_yes_on_platform else right
        no_market = left if left.platform == opportunity.buy_no_on_platform else right
        
        yes_bet = opportunity.max_size_estimate * opportunity.breakdown.yes_leg_cost
        no_bet = opportunity.max_size_estimate * opportunity.breakdown.no_leg_cost
        
        logger.info(
            "Arb: buy YES on %s ($%.2f), NO on %s ($%.2f) | edge=%.4f | size=%.4f | score=%.2f | YES=%s | NO=%s",
            opportunity.buy_yes_on_platform,
            yes_bet,
            opportunity.buy_no_on_platform,
            no_bet,
            opportunity.breakdown.net_edge_percentage,
            opportunity.max_size_estimate,
            opportunity.candidate.explanation.score,
            market_link(yes_market),
            market_link(no_market),
        )
