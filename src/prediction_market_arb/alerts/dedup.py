"""Alert deduplication wrapper for repeated scan loops."""

from __future__ import annotations

from datetime import timedelta

from prediction_market_arb.alerts.base import AlertSink
from prediction_market_arb.models.opportunity import ArbitrageOpportunity
from prediction_market_arb.utils.time import utc_now


class DedupingAlertSink(AlertSink):
    """Suppress duplicate alerts for the same opportunity signature in a time window."""

    def __init__(self, sink: AlertSink, window_seconds: int) -> None:
        self._sink = sink
        self._window = timedelta(seconds=max(0, window_seconds))
        self._last_seen: dict[str, object] = {}

    def send(self, opportunity: ArbitrageOpportunity) -> None:
        signature = _opportunity_signature(opportunity)
        now = utc_now()
        last = self._last_seen.get(signature)

        if last is not None and self._window.total_seconds() > 0:
            elapsed = now - last
            if elapsed < self._window:
                return

        self._last_seen[signature] = now
        self._sink.send(opportunity)


def _opportunity_signature(opportunity: ArbitrageOpportunity) -> str:
    candidate = opportunity.candidate
    a = candidate.market_a
    b = candidate.market_b
    return (
        f"{opportunity.buy_yes_on_platform}|{opportunity.buy_no_on_platform}|"
        f"{a.platform}:{a.market_id}|{b.platform}:{b.market_id}"
    )
