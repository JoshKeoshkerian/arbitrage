from __future__ import annotations

from datetime import UTC, datetime

from prediction_market_arb.config import Settings
from prediction_market_arb.models.market import FeeModel, NormalizedMarket
from prediction_market_arb.services.scanner import ScannerService
from prediction_market_arb.storage.db import init_db, make_engine, make_session_factory
from prediction_market_arb.storage.repository import Repository


def _market(
    platform: str,
    market_id: str,
    yes_ask: float,
    no_ask: float,
    title: str = "Will US CPI be above 3.0% in Dec 2026?",
    category: str | None = "economy",
) -> NormalizedMarket:
    now = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    return NormalizedMarket(
        platform=platform,
        market_id=market_id,
        title=title,
        category=category,
        status="open",
        close_time=now,
        best_yes_ask=yes_ask,
        best_no_ask=no_ask,
        best_yes_bid=yes_ask - 0.01,
        best_no_bid=no_ask - 0.01,
        yes_depth=100,
        no_depth=100,
        fee_model=FeeModel(platform=platform, fee_bps=0),
        raw_payload={},
        fetched_at=now,
    )


def test_scanner_builds_candidates_for_all_platform_pairs(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()
    repo = Repository(session)
    scanner = ScannerService(Settings(), [], repo, [])

    try:
        source_markets = {
            "alpha": [_market("alpha", "a", yes_ask=0.40, no_ask=0.70)],
            "beta": [_market("beta", "b", yes_ask=0.45, no_ask=0.50)],
            "gamma": [_market("gamma", "c", yes_ask=0.44, no_ask=0.52)],
        }

        candidates = scanner._build_candidates(source_markets, persist=False)

        assert len(candidates) == 3
    finally:
        session.close()



def test_scanner_finds_intra_market_arb_without_cross_platform_match(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()
    repo = Repository(session)
    settings = Settings(
        ENABLE_INTRA_MARKET_ARB=True,
        MATCH_CONFIDENCE_THRESHOLD=0.9,
        MIN_NET_EDGE=0.001,
        SLIPPAGE_BPS=0,
    )
    scanner = ScannerService(settings, [], repo, [])

    try:
        source_markets = {
            "alpha": [_market("alpha", "a", yes_ask=0.40, no_ask=0.55)],
        }

        opportunities = scanner._scan_opportunities(source_markets)

        assert len(opportunities) == 1
        assert opportunities[0].buy_yes_on_platform == "alpha"
        assert opportunities[0].buy_no_on_platform == "alpha"
        assert opportunities[0].breakdown.net_edge_percentage > 0
    finally:
        session.close()


def test_scanner_top_candidates_returns_sorted_rows(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()
    repo = Repository(session)
    settings = Settings(MATCH_CONFIDENCE_THRESHOLD=0.4)
    scanner = ScannerService(settings, [], repo, [])

    try:
        source_markets = {
            "alpha": [
                _market("alpha", "a1", yes_ask=0.40, no_ask=0.60),
                _market("alpha", "a2", yes_ask=0.41, no_ask=0.59),
            ],
            "beta": [
                _market("beta", "b1", yes_ask=0.42, no_ask=0.58),
            ],
        }
        scanner.fetch_all = lambda: source_markets

        rows = scanner.find_top_candidates(limit=2, min_score=0.4)

        assert len(rows) >= 1
        assert rows[0].explanation.score >= rows[-1].explanation.score
    finally:
        session.close()


def test_dual_scan_filters_implausible_speculative_matches(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()
    repo = Repository(session)
    settings = Settings(
        MATCH_CONFIDENCE_THRESHOLD=0.9,
        MIN_NET_EDGE=0.0,
        ALLOW_IMPLAUSIBLE_MATCHES=False,
    )
    scanner = ScannerService(settings, [], repo, [])

    try:
        source_markets = {
            "alpha": [
                _market(
                    "alpha",
                    "musk",
                    yes_ask=0.20,
                    no_ask=0.85,
                    title="Will Elon Musk become TIME Person of the Year in 2026?",
                    category="politics",
                )
            ],
            "beta": [
                _market(
                    "beta",
                    "gta6",
                    yes_ask=0.85,
                    no_ask=0.20,
                    title="Will GTA 6 launch before July 2027?",
                    category="gaming",
                )
            ],
        }
        scanner.fetch_all = lambda: source_markets

        confirmed, speculative = scanner.run_dual_scan(
            paper_trade=False,
            speculative_confidence_floor=0.05,
            send_speculative_alerts=False,
        )

        assert confirmed == []
        assert speculative == []
    finally:
        session.close()


def test_scanner_candidate_funnel_summary(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()
    repo = Repository(session)
    settings = Settings(MATCH_CONFIDENCE_THRESHOLD=0.4)
    scanner = ScannerService(settings, [], repo, [])

    try:
        source_markets = {
            "alpha": [_market("alpha", "a", yes_ask=0.40, no_ask=0.60)],
            "beta": [_market("beta", "b", yes_ask=0.42, no_ask=0.58)],
        }
        scanner.fetch_all = lambda: source_markets

        summary = scanner.summarize_candidate_funnel(threshold=0.4)

        assert summary["raw_candidates"] == 1
        assert summary["score_passed"] >= summary["plausible_passed"]
        assert summary["rejected_low_score"] >= 0
        assert summary["rejected_implausible"] >= 0
    finally:
        session.close()


def test_scanner_top_raw_assessments_returns_rows(env_setup: str) -> None:
    engine = make_engine(f"sqlite:///{env_setup}")
    init_db(engine)
    session = make_session_factory(engine)()
    repo = Repository(session)
    settings = Settings(MATCH_CONFIDENCE_THRESHOLD=0.4, MIN_NET_EDGE=0.5)
    scanner = ScannerService(settings, [], repo, [])

    try:
        source_markets = {
            "alpha": [_market("alpha", "a", yes_ask=0.40, no_ask=0.60)],
            "beta": [_market("beta", "b", yes_ask=0.42, no_ask=0.58)],
        }
        scanner.fetch_all = lambda: source_markets

        rows = scanner.find_top_raw_assessments(limit=5, min_score=0.4)

        assert rows
    finally:
        session.close()