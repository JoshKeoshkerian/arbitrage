"""Discord webhook alert sink."""

from __future__ import annotations

import logging

import httpx

from prediction_market_arb.alerts.base import AlertSink, market_link
from prediction_market_arb.models.opportunity import ArbitrageOpportunity

logger = logging.getLogger(__name__)


class DiscordAlertSink(AlertSink):
    """Send concise opportunity messages to Discord."""

    def __init__(self, webhook_url: str) -> None:
        self.webhook_url = webhook_url

    def send(self, opportunity: ArbitrageOpportunity) -> None:
        left = opportunity.candidate.market_a
        right = opportunity.candidate.market_b
        yes_market = left if left.platform == opportunity.buy_yes_on_platform else right
        no_market = left if left.platform == opportunity.buy_no_on_platform else right
        
        yes_bet = opportunity.max_size_estimate * opportunity.breakdown.yes_leg_cost
        no_bet = opportunity.max_size_estimate * opportunity.breakdown.no_leg_cost

        text = (
            f"Arb opportunity: {opportunity.buy_yes_on_platform} YES (${yes_bet:.2f}) "
            f"vs {opportunity.buy_no_on_platform} NO (${no_bet:.2f})\n"
            f"Titles: {left.title} | {right.title}\n"
            f"IDs: A {left.market_id} | B {right.market_id}\n"
            f"YES leg link: {market_link(yes_market)}\n"
            f"NO leg link: {market_link(no_market)}\n"
            f"Pair links: A {market_link(left)} | B {market_link(right)}\n"
            f"Confidence: {opportunity.candidate.explanation.score:.2f} | "
            f"Net edge: {opportunity.breakdown.net_edge_percentage:.2%} | "
            f"Max size: {opportunity.max_size_estimate:.2f} contracts\n"
            f"Warnings: {', '.join(opportunity.warnings) if opportunity.warnings else 'none'}"
        )
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(self.webhook_url, json={"content": text})
                resp.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Discord alert failed: %s", exc)
