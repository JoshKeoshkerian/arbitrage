"""Seed realistic sample normalized market data for demo mode."""

from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.constants import KALSHI, POLYMARKET
from prediction_market_arb.models.market import FeeModel, NormalizedMarket


def sample_markets() -> list[NormalizedMarket]:
    """Provide deterministic local sample markets."""

    base_time = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    return [
        NormalizedMarket(
            platform=POLYMARKET,
            market_id="poly-cpi-2026",
            url="https://polymarket.com/search?q=US+CPI+above+3.0%25+Dec+2026",
            title="Will US CPI be above 3.0% in Dec 2026?",
            rules_text="Resolves YES if Bureau of Labor Statistics CPI YoY > 3.0%.",
            category="economy",
            status="open",
            close_time=base_time,
            best_yes_ask=0.42,
            best_no_ask=0.60,
            best_yes_bid=0.41,
            best_no_bid=0.58,
            yes_depth=300,
            no_depth=250,
            fee_model=FeeModel(platform=POLYMARKET, fee_bps=20),
            raw_payload={"demo": True},
            fetched_at=base_time,
        ),
        NormalizedMarket(
            platform=KALSHI,
            market_id="kalshi-cpi-2026",
            url="https://kalshi.com/markets?search=CPI",
            title="US CPI above 3.0% in Dec 2026?",
            rules_text="YES if CPI year-over-year release for Dec 2026 exceeds 3.0%.",
            category="economy",
            status="open",
            close_time=base_time,
            best_yes_ask=0.46,
            best_no_ask=0.52,
            best_yes_bid=0.45,
            best_no_bid=0.50,
            yes_depth=280,
            no_depth=280,
            fee_model=FeeModel(platform=KALSHI, fee_bps=20),
            raw_payload={"demo": True},
            fetched_at=base_time,
        ),
        NormalizedMarket(
            platform=POLYMARKET,
            market_id="poly-false-positive",
            url="https://polymarket.com/search?q=inflation+4.0%25+Dec+2027",
            title="Will inflation be above 4.0% by Dec 2027?",
            rules_text="Resolves YES on YoY CPI > 4.0% in Dec 2027.",
            category="economy",
            status="open",
            close_time=datetime(2027, 12, 20, 21, 0, tzinfo=UTC),
            best_yes_ask=0.35,
            best_no_ask=0.67,
            best_yes_bid=0.33,
            best_no_bid=0.65,
            yes_depth=100,
            no_depth=100,
            fee_model=FeeModel(platform=POLYMARKET, fee_bps=20),
            raw_payload={"demo": True},
            fetched_at=base_time,
        ),
        NormalizedMarket(
            platform=KALSHI,
            market_id="kalshi-low-liq",
            url="https://kalshi.com/markets?search=championship",
            title="Will Team A win the 2026 championship?",
            rules_text="YES if Team A is champion after final game.",
            category="sports",
            status="open",
            close_time=datetime(2026, 11, 15, 22, 0, tzinfo=UTC),
            best_yes_ask=0.62,
            best_no_ask=0.44,
            best_yes_bid=0.60,
            best_no_bid=0.42,
            yes_depth=2,
            no_depth=2,
            fee_model=FeeModel(platform=KALSHI, fee_bps=20),
            raw_payload={"demo": True},
            fetched_at=base_time,
        ),
    ]
