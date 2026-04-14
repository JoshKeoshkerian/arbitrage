"""Polling scheduler for repeated scans."""

from __future__ import annotations

import logging
import time

from prediction_market_arb.services.scanner import ScannerService

logger = logging.getLogger(__name__)


def run_loop(scanner: ScannerService, interval_seconds: int, paper_trade: bool) -> None:
    """Run scanner forever with fixed polling interval."""

    while True:
        opportunities = scanner.run_scan(paper_trade=paper_trade)
        logger.info("Completed scan loop iteration with %s opportunities", len(opportunities))
        time.sleep(interval_seconds)
