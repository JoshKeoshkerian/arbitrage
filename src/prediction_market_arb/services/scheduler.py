"""Polling scheduler for repeated scans."""

from __future__ import annotations

import logging
import time

from prediction_market_arb.alerts.dedup import DedupingAlertSink
from prediction_market_arb.services.scanner import ScannerService

logger = logging.getLogger(__name__)


def run_loop(
    scanner: ScannerService,
    interval_seconds: int,
    paper_trade: bool,
    dedup_window_seconds: int = 900,
    diagnostics_limit: int = 0,
) -> None:
    """Run scanner forever with fixed polling interval."""

    if dedup_window_seconds > 0:
        scanner.alert_sinks = [
            DedupingAlertSink(sink, window_seconds=dedup_window_seconds)
            for sink in scanner.alert_sinks
        ]
        logger.info("Alert dedup enabled with %ss window", dedup_window_seconds)

    while True:
        opportunities = scanner.run_scan(paper_trade=paper_trade)
        logger.info("Completed scan loop iteration with %s opportunities", len(opportunities))

        if diagnostics_limit > 0:
            top = scanner.find_top_candidates(limit=diagnostics_limit, min_score=0.5)
            for idx, candidate in enumerate(top, start=1):
                logger.info(
                    "Top candidate #%s | score=%.2f | %s <> %s",
                    idx,
                    candidate.explanation.score,
                    candidate.market_a.title,
                    candidate.market_b.title,
                )
        time.sleep(interval_seconds)
