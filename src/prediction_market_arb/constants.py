"""Project-wide constants."""

from __future__ import annotations

APP_NAME = "prediction-market-arbitrage-scanner"
DEFAULT_DB_PATH = "sqlite:///data/arb_scanner.db"
UTC = "UTC"
POLYMARKET = "polymarket"
KALSHI = "kalshi"
PREDICTIT = "predictit"
SUPPORTED_PLATFORMS = {POLYMARKET, KALSHI, PREDICTIT}
