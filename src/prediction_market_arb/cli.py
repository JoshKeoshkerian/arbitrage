"""Typer CLI for scanner workflows."""

from __future__ import annotations

import platform
from typing import Annotated

import typer
from sqlalchemy.orm import Session

from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.adapters.kalshi import KalshiAdapter
from prediction_market_arb.adapters.polymarket import PolymarketAdapter
from prediction_market_arb.adapters.predictit import PredictItAdapter
from prediction_market_arb.alerts.base import AlertSink
from prediction_market_arb.alerts.console import ConsoleAlertSink
from prediction_market_arb.alerts.discord import DiscordAlertSink
from prediction_market_arb.config import Settings, get_settings
from prediction_market_arb.constants import KALSHI, POLYMARKET, PREDICTIT
from prediction_market_arb.demo.seed_sample_data import sample_markets
from prediction_market_arb.logging_config import configure_logging
from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.services.scanner import ScannerService
from prediction_market_arb.services.scheduler import run_loop
from prediction_market_arb.storage.db import init_db, make_engine, make_session_factory
from prediction_market_arb.storage.repository import Repository

app = typer.Typer(help="Prediction market arbitrage scanner (read-only + paper trading only).")
fetch_app = typer.Typer(help="Fetch market data from a specific adapter or all enabled adapters.")
app.add_typer(fetch_app, name="fetch")


class DemoAdapter(MarketDataAdapter):
    """In-memory adapter used for deterministic demo scans."""

    def __init__(self, name: str, rows: list[NormalizedMarket]) -> None:
        self.name = name
        self._rows = rows

    def fetch_markets(self, limit: int) -> list[NormalizedMarket]:
        return self._rows[:limit]


def _session_and_repo(settings: Settings) -> tuple[Session, Repository]:
    engine = make_engine(settings.database_url)
    init_db(engine)
    session = make_session_factory(engine)()
    return session, Repository(session)


def _adapters(settings: Settings, use_demo_data: bool = False) -> list[MarketDataAdapter]:
    if use_demo_data:
        rows = sample_markets()
        return [
            DemoAdapter(POLYMARKET, [m for m in rows if m.platform == POLYMARKET]),
            DemoAdapter(KALSHI, [m for m in rows if m.platform == KALSHI]),
        ]

    adapters: list[MarketDataAdapter] = []
    if settings.enable_polymarket:
        adapters.append(PolymarketAdapter(settings))
    if settings.enable_kalshi:
        adapters.append(KalshiAdapter(settings))
    if settings.enable_predictit:
        adapters.append(PredictItAdapter(settings))
    return adapters


def _alert_sinks(settings: Settings) -> list[AlertSink]:
    sinks: list[AlertSink] = [ConsoleAlertSink()]
    if settings.discord_webhook_url:
        sinks.append(DiscordAlertSink(str(settings.discord_webhook_url)))
    return sinks


@app.command("init-db")
def init_db_cmd() -> None:
    """Initialize SQLite database tables."""

    settings = get_settings()
    engine = make_engine(settings.database_url)
    init_db(engine)
    typer.echo(f"Initialized DB: {settings.database_url}")


@fetch_app.command("polymarket")
def fetch_polymarket(limit: int = typer.Option(10, min=1, help="Max markets to fetch.")) -> None:
    """Fetch from Polymarket adapter and print count."""

    settings = get_settings()
    configure_logging(settings.log_level)
    adapter = PolymarketAdapter(settings)
    markets = adapter.fetch_markets(limit)
    typer.echo(f"polymarket: fetched {len(markets)} markets")


@fetch_app.command("kalshi")
def fetch_kalshi(limit: int = typer.Option(10, min=1, help="Max markets to fetch.")) -> None:
    """Fetch from Kalshi adapter and print count."""

    settings = get_settings()
    configure_logging(settings.log_level)
    adapter = KalshiAdapter(settings)
    markets = adapter.fetch_markets(limit)
    typer.echo(f"kalshi: fetched {len(markets)} markets")


@fetch_app.command("predictit")
def fetch_predictit(limit: int = typer.Option(10, min=1, help="Max markets to fetch.")) -> None:
    """Fetch from PredictIt adapter and print count."""

    settings = get_settings()
    configure_logging(settings.log_level)
    adapter = PredictItAdapter(settings)
    markets = adapter.fetch_markets(limit)
    typer.echo(f"predictit: fetched {len(markets)} markets")


@fetch_app.command("all")
def fetch_all(limit: int = typer.Option(10, min=1, help="Max markets per source.")) -> None:
    """Fetch from all enabled adapters."""

    settings = get_settings()
    settings.max_markets_per_source = limit
    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(settings, _adapters(settings), repo, _alert_sinks(settings))
        fetched = scanner.fetch_all()
        for platform_name, markets in fetched.items():
            typer.echo(f"{platform_name}: fetched {len(markets)}")
    finally:
        session.close()


@app.command("scan")
def scan(
    paper_trade: bool = typer.Option(
        False,
        "--paper-trade",
        help="Simulate paper trades for opportunities.",
    ),
    use_demo_data: bool = typer.Option(
        False,
        "--use-demo-data",
        help="Use deterministic demo data.",
    ),
    min_net_edge: Annotated[
        float | None,
        typer.Option(help="Override minimum net edge threshold.", min=0.0),
    ] = None,
    min_net_unit_profit: Annotated[
        float | None,
        typer.Option(help="Override minimum absolute net locked profit per unit.", min=0.0),
    ] = None,
    match_threshold: Annotated[
        float | None,
        typer.Option(help="Override match confidence threshold.", min=0.0, max=1.0),
    ] = None,
) -> None:
    """Run one scan cycle: fetch, match, evaluate, store, and alert."""

    settings = get_settings()
    configure_logging(settings.log_level)
    if min_net_edge is not None:
        settings.min_net_edge = min_net_edge
    if min_net_unit_profit is not None:
        settings.min_net_unit_profit = min_net_unit_profit
    if match_threshold is not None:
        settings.match_confidence_threshold = match_threshold

    if paper_trade and not settings.paper_trading_enabled and not use_demo_data:
        raise typer.BadParameter(
            "Paper trading is disabled. Set PAPER_TRADING_ENABLED=true in .env "
            "(or prefix the command with PAPER_TRADING_ENABLED=true) to use --paper-trade."
        )

    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(
            settings,
            _adapters(settings, use_demo_data),
            repo,
            _alert_sinks(settings),
        )
        opportunities = scanner.run_scan(paper_trade=paper_trade)
        typer.echo(f"Found {len(opportunities)} opportunities")
    finally:
        session.close()


@app.command("scan-dual")
def scan_dual(
    paper_trade: bool = typer.Option(
        False,
        "--paper-trade",
        help="Simulate paper trades for opportunities.",
    ),
    use_demo_data: bool = typer.Option(
        False,
        "--use-demo-data",
        help="Use deterministic demo data.",
    ),
    speculative_confidence_floor: Annotated[
        float | None,
        typer.Option(help="Lower bound for speculative feed confidence.", min=0.0, max=1.0),
    ] = None,
    min_net_unit_profit: Annotated[
        float | None,
        typer.Option(help="Override minimum absolute net locked profit per unit.", min=0.0),
    ] = None,
    send_speculative_alerts: bool = typer.Option(
        False,
        "--send-speculative-alerts",
        help="Send speculative feed alerts to configured sinks.",
    ),
) -> None:
    """Run scan with two feeds: confirmed and speculative opportunities."""

    settings = get_settings()
    configure_logging(settings.log_level)

    floor = (
        speculative_confidence_floor
        if speculative_confidence_floor is not None
        else settings.speculative_confidence_floor
    )
    if min_net_unit_profit is not None:
        settings.min_net_unit_profit = min_net_unit_profit

    if paper_trade and not settings.paper_trading_enabled and not use_demo_data:
        raise typer.BadParameter(
            "Paper trading is disabled. Set PAPER_TRADING_ENABLED=true in .env "
            "(or prefix the command with PAPER_TRADING_ENABLED=true) to use --paper-trade."
        )

    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(
            settings,
            _adapters(settings, use_demo_data),
            repo,
            _alert_sinks(settings),
        )
        confirmed, speculative = scanner.run_dual_scan(
            paper_trade=paper_trade,
            speculative_confidence_floor=floor,
            send_speculative_alerts=send_speculative_alerts,
        )
        typer.echo(f"Confirmed opportunities: {len(confirmed)}")
        typer.echo(f"Speculative opportunities: {len(speculative)}")

        for idx, opp in enumerate(confirmed[:5], start=1):
            typer.echo(
                f"[confirmed #{idx}] edge={opp.breakdown.net_edge_percentage:.2%} "
                f"score={opp.candidate.explanation.score:.2f} "
                f"{opp.buy_yes_on_platform}/{opp.buy_no_on_platform}"
            )
        for idx, opp in enumerate(speculative[:5], start=1):
            typer.echo(
                f"[speculative #{idx}] edge={opp.breakdown.net_edge_percentage:.2%} "
                f"score={opp.candidate.explanation.score:.2f} "
                f"{opp.buy_yes_on_platform}/{opp.buy_no_on_platform}"
            )
    finally:
        session.close()


@app.command("opportunities")
def opportunities(limit: int = typer.Option(20, min=1, help="Rows to list.")) -> None:
    """List recent stored opportunities."""

    settings = get_settings()
    session, repo = _session_and_repo(settings)
    try:
        rows = repo.list_recent_opportunities(limit=limit)
        if not rows:
            typer.echo("No opportunities in database yet.")
            return
        for row in rows:
            typer.echo(
                f"#{row.id} {row.buy_yes_on_platform}/{row.buy_no_on_platform} "
                f"edge={row.net_edge_percentage:.2%} size={row.max_size_estimate:.2f} "
                f"score={row.confidence_score:.2f}"
            )
    finally:
        session.close()


@app.command("near-misses")
def near_misses(
    limit: int = typer.Option(10, min=1, help="Rows to list."),
    use_demo_data: bool = typer.Option(
        False,
        "--use-demo-data",
        help="Use deterministic demo data.",
    ),
) -> None:
    """Show top near-miss opportunities just below edge threshold."""

    settings = get_settings()
    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(
            settings,
            _adapters(settings, use_demo_data),
            repo,
            _alert_sinks(settings),
        )
        rows = scanner.find_near_misses(limit=limit)
        if not rows:
            typer.echo("No near-miss opportunities found.")
            return
        for idx, row in enumerate(rows, start=1):
            gap = settings.min_net_edge - row.breakdown.net_edge_percentage
            typer.echo(
                f"#{idx} {row.buy_yes_on_platform}/{row.buy_no_on_platform} "
                f"edge={row.breakdown.net_edge_percentage:.2%} "
                f"unit_profit={row.breakdown.net_unit_profit:.4f} "
                f"threshold_gap={gap:.2%} size={row.max_size_estimate:.2f} "
                f"score={row.candidate.explanation.score:.2f}"
            )
        typer.echo(
            f"Note: edge is ROI on cost basis; current thresholds are "
            f"MIN_NET_EDGE={settings.min_net_edge:.2%}, "
            f"MIN_NET_UNIT_PROFIT={settings.min_net_unit_profit:.4f}"
        )
    finally:
        session.close()


@app.command("diagnostics")
def diagnostics(
    limit: int = typer.Option(10, min=1, help="Rows to list."),
    min_score: Annotated[
        float,
        typer.Option(help="Minimum match score to include.", min=0.0, max=1.0),
    ] = 0.5,
    use_demo_data: bool = typer.Option(
        False,
        "--use-demo-data",
        help="Use deterministic demo data.",
    ),
) -> None:
    """Show top plausible cross-platform candidates even without arb opportunities."""

    settings = get_settings()
    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(
            settings,
            _adapters(settings, use_demo_data),
            repo,
            _alert_sinks(settings),
        )
        rows = scanner.find_top_candidates(limit=limit, min_score=min_score)
        if not rows:
            typer.echo("No plausible candidates found.")
            return
        for idx, row in enumerate(rows, start=1):
            typer.echo(
                f"#{idx} score={row.explanation.score:.2f} "
                f"{row.market_a.platform}:{row.market_a.market_id} <> "
                f"{row.market_b.platform}:{row.market_b.market_id}"
            )
    finally:
        session.close()


@app.command("raw-assessments")
def raw_assessments(
    limit: int = typer.Option(10, min=1, help="Rows to list."),
    min_score: Annotated[
        float,
        typer.Option(help="Minimum match score to include.", min=0.0, max=1.0),
    ] = 0.5,
    use_demo_data: bool = typer.Option(
        False,
        "--use-demo-data",
        help="Use deterministic demo data.",
    ),
) -> None:
    """Show top pre-threshold opportunity assessments for profitability debugging."""

    settings = get_settings()
    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(
            settings,
            _adapters(settings, use_demo_data),
            repo,
            _alert_sinks(settings),
        )
        rows = scanner.find_top_raw_assessments(limit=limit, min_score=min_score)
        if not rows:
            typer.echo("No assessed opportunities found.")
            return
        for idx, row in enumerate(rows, start=1):
            typer.echo(
                f"#{idx} edge={row.breakdown.net_edge_percentage:.2%} "
                f"unit_profit={row.breakdown.net_unit_profit:.4f} "
                f"gross_edge={row.breakdown.gross_edge:.4f} fees={row.breakdown.total_fees:.4f} "
                f"size={row.max_size_estimate:.2f} score={row.candidate.explanation.score:.2f} "
                f"{row.buy_yes_on_platform}/{row.buy_no_on_platform}"
            )
    finally:
        session.close()


@app.command("match-funnel")
def match_funnel(
    threshold: Annotated[
        float | None,
        typer.Option(help="Optional confidence threshold override.", min=0.0, max=1.0),
    ] = None,
    use_demo_data: bool = typer.Option(
        False,
        "--use-demo-data",
        help="Use deterministic demo data.",
    ),
) -> None:
    """Show candidate rejection counts for low-score vs implausible gates."""

    settings = get_settings()
    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(
            settings,
            _adapters(settings, use_demo_data),
            repo,
            _alert_sinks(settings),
        )
        summary = scanner.summarize_candidate_funnel(threshold=threshold)
        typer.echo(f"raw_candidates={summary['raw_candidates']}")
        typer.echo(f"score_passed={summary['score_passed']}")
        typer.echo(f"plausible_passed={summary['plausible_passed']}")
        typer.echo(f"rejected_low_score={summary['rejected_low_score']}")
        typer.echo(f"rejected_implausible={summary['rejected_implausible']}")
    finally:
        session.close()


@app.command("demo-seed")
def demo_seed() -> None:
    """Seed deterministic sample market snapshots into local DB."""

    settings = get_settings()
    session, repo = _session_and_repo(settings)
    try:
        for market in sample_markets():
            repo.store_market_snapshot(market)
        typer.echo("Inserted demo market snapshots")
    finally:
        session.close()


@app.command("run-loop")
def run_loop_cmd(
    paper_trade: bool = typer.Option(False, "--paper-trade", help="Enable simulated paper trades."),
    dedup_window_seconds: int = typer.Option(
        900,
        min=0,
        help="Suppress duplicate alerts for this many seconds.",
    ),
    diagnostics_limit: int = typer.Option(
        5,
        min=0,
        help="Log top plausible candidates each loop iteration (0 disables).",
    ),
) -> None:
    """Run polling scanner loop."""

    settings = get_settings()
    configure_logging(settings.log_level)
    session, repo = _session_and_repo(settings)
    try:
        scanner = ScannerService(settings, _adapters(settings), repo, _alert_sinks(settings))
        run_loop(
            scanner,
            settings.polling_interval_seconds,
            paper_trade,
            dedup_window_seconds=dedup_window_seconds,
            diagnostics_limit=diagnostics_limit,
        )
    finally:
        session.close()


@app.command("doctor")
def doctor() -> None:
    """Validate runtime dependencies and basic scanner configuration."""

    settings = get_settings()
    checks: list[tuple[str, bool, str]] = []

    py_ok = tuple(int(x) for x in platform.python_version_tuple()[:2]) >= (3, 11)
    checks.append(("Python >= 3.11", py_ok, platform.python_version()))

    try:
        session, _repo = _session_and_repo(settings)
        session.close()
        checks.append(("Database connectivity", True, settings.database_url))
    except Exception as exc:  # noqa: BLE001
        checks.append(("Database connectivity", False, str(exc)))

    checks.append(("SAFE_MODE enabled", settings.safe_mode, str(settings.safe_mode)))
    checks.append(
        (
            "Paper trading enabled",
            True,
            str(settings.paper_trading_enabled),
        )
    )
    checks.append(
        (
            "Discord webhook configured (optional)",
            True,
            "set" if settings.discord_webhook_url else "not set",
        )
    )

    try:
        adapters = _adapters(settings)
        ok = len(adapters) > 0
        details = []
        for adp in adapters:
            details.append(f"{adp.name}:{len(adp.fetch_markets(1))}")
        checks.append(("Adapter fetch", ok, ", ".join(details) if details else "none enabled"))
    except Exception as exc:  # noqa: BLE001
        checks.append(
            (
                "Adapter fetch",
                False,
                f"live fetch failed, set ADAPTER_MOCK_MODE=true ({exc})",
            )
        )

    failed = False
    for label, passed, detail in checks:
        marker = "OK" if passed else "FAIL"
        typer.echo(f"[{marker}] {label}: {detail}")
        if not passed:
            failed = True

    if failed:
        raise typer.Exit(code=1)


@app.callback()
def callback() -> None:
    """CLI callback hook for shared setup."""

    configure_logging(get_settings().log_level)


if __name__ == "__main__":
    app()
