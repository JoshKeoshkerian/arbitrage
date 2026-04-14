from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.storage.db import init_db, make_engine, make_session_factory
from prediction_market_arb.storage.repository import Repository


def test_repository_stores_market(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()

    repo = Repository(session)
    market = NormalizedMarket(
        platform="polymarket",
        market_id="abc",
        title="Will test happen?",
        category="test",
        status="open",
        close_time=datetime(2026, 1, 1, tzinfo=UTC),
        best_yes_ask=0.5,
        best_no_ask=0.5,
        best_yes_bid=0.49,
        best_no_bid=0.49,
        yes_depth=10,
        no_depth=10,
        fee_model=FeeModel(platform="polymarket", fee_bps=20),
        raw_payload={"id": "abc"},
        fetched_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    repo.store_market_snapshot(market)
    session.close()
