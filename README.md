# prediction-market-arbitrage-scanner

Production-quality MVP scanner and simulator for cross-platform prediction market arbitrage research.

This project is intentionally **safe by default**:
- `SAFE_MODE=true` by default
- Read-only data fetchers only
- No live order placement implementation
- Paper-trading simulation only

## Why prediction market arbitrage is hard

Even when two markets look similar, profitable execution can fail due to:
- subtle differences in market resolution criteria
- timing mismatch in close/resolve windows
- executable spread and slippage
- fees and contract-specific payout mechanics
- shallow displayed liquidity and partial fills

This MVP is designed to bias toward **false negatives over false positives** and to include warnings when event equivalence is uncertain.

## Architecture

```text
+----------------------+  +---------------------+  +----------------------+
|   Kalshi Adapter     |  |   PredictIt Adapter |  |  Polymarket Adapter  |
| (read-only REST)     |  | (read-only REST)    |  | (optional, opt-in)   |
+----------+-----------+  +----------+----------+  +----------+-----------+
           |                         |                         |
           +-------------+-----------+-------------------------+
                         v
              +-----------------------+
              | Normalized Market     |
              | Schema (Pydantic)     |
              +-----------+-----------+
                          |
                          v
              +-----------------------+
              | Matching Engine       |
              | - parser/entities     |
              | - fuzzy scorer        |
              | - semantic penalties  |
              +-----------+-----------+
                          |
                          v
              +-----------------------+
              | Arbitrage Engine      |
              | - executable asks     |
              | - slippage + fees     |
              | - size/depth checks   |
              +-----+-----------+-----+
                    |           |
                    v           v
           +-------------+   +----------------+
           | SQLite DB   |   | Alert Sinks    |
           | snapshots,  |   | console/discord|
           | matches,    |   +----------------+
           | opportunities,
           | paper trades|
           +-------------+
```

## Repository layout

Key package path: `src/prediction_market_arb`

- `adapters/`: source-specific read-only APIs
- `matching/`: strict cross-platform equivalence scoring
- `engine/`: arbitrage, sizing, filtering, paper trading logic
- `alerts/`: console and Discord notifications
- `storage/`: SQLAlchemy tables and repository
- `services/`: scanner orchestration and polling loop
- `demo/`: deterministic sample data seeding

## Quick start (Codespaces)

1. Open this repository in GitHub Codespaces.
2. Devcontainer post-create runs `uv sync --dev` and installs pre-commit.
3. Copy env file and adjust if needed:

```bash
cp .env.example .env
```

4. Initialize DB and run a demo scan:

```bash
uv run arb init-db
uv run arb scan --use-demo-data --paper-trade
uv run arb opportunities
```

## Local setup

Prereqs:
- Python 3.11+
- `uv` installed

Install and checks:

```bash
make install
make lint
make typecheck
make test
```

## Configuration

Environment variables are loaded from `.env` via pydantic settings.

- `APP_ENV`
- `LOG_LEVEL`
- `DATABASE_URL`
- `POLLING_INTERVAL_SECONDS`
- `MATCH_CONFIDENCE_THRESHOLD`
- `STRICT_MATCH_CONFIDENCE_THRESHOLD`
- `MIN_NET_EDGE`
- `SLIPPAGE_BPS`
- `DEFAULT_FEE_BPS`
- `DISCORD_WEBHOOK_URL`
- `ENABLE_POLYMARKET`
- `ENABLE_KALSHI`
- `ENABLE_PREDICTIT`
- `MAX_MARKETS_PER_SOURCE`
- `SAFE_MODE`
- `STRICT_MODE`
- `ALLOW_IMPLAUSIBLE_MATCHES`
- `PAPER_TRADING_ENABLED`
- `HTTP_TIMEOUT_SECONDS`
- `HTTP_MAX_RETRIES`
- `ADAPTER_MOCK_MODE`

See `.env.example` for defaults.

## CLI usage

```bash
arb init-db
arb fetch polymarket
arb fetch kalshi
arb fetch predictit
arb fetch all
arb demo-seed
arb scan
arb scan --paper-trade
arb scan --use-demo-data --paper-trade
arb diagnostics --limit 10 --min-score 0.5
arb opportunities
arb run-loop --dedup-window-seconds 900 --diagnostics-limit 5
arb doctor

# One-click loop control in VS Code
# Command Palette -> "Tasks: Run Task" -> choose one:
# - Arb Loop: Start
# - Arb Loop: Stop
# - Arb Loop: Status
# - Arb Loop: Logs

# Optional shell shortcuts
make loop-start
make loop-stop
make loop-status
make loop-logs
```

## Matching approach

The matcher combines weighted signals and emits an explainability object:

```json
{
  "score": 0.91,
  "signals": {
    "title_fuzzy": 0.94,
    "date_match": 1.0,
    "threshold_match": 1.0,
    "entity_overlap": 0.85,
    "polarity_match": 1.0,
    "rules_consistency": 0.8,
    "category_overlap": 1.0,
    "close_time_proximity": 0.9
  },
  "warnings": []
}
```

Conservative behavior:
- confidence filtering with configurable threshold
- strong penalties for threshold/date/polarity/rules mismatch
- borderline matches marked `manual_review_recommended`
- optional strict mode requiring very high confidence

## Arbitrage math

For each direction (buy YES on A + buy NO on B):

- `gross_unit_cost(yes_ask, no_ask, slippage_bps)`
- `fee_adjusted_unit_cost(...)`
- `net_unit_profit = 1 - fee_adjusted_unit_cost`
- `net_edge_percentage = net_unit_profit / fee_adjusted_unit_cost`
- `max_size_from_depth = min(yes_depth, no_depth)`
- `size_weighted_expected_profit = max(0, net_unit_profit) * size`

Only opportunities above `MIN_NET_EDGE` are stored/alerted.

## Demo mode and resilience

External APIs can change. To keep the project usable:
- adapters are isolated and defensive
- retries + fallback to mock markets are built in
- `--use-demo-data` provides deterministic local scan behavior
- `arb doctor` validates basic runtime health and adapter behavior

## Safety disclaimer

This MVP is for **research/scanning/paper trading only**.

- No live trading execution is implemented.
- Future execution interfaces are intentionally blocked via `NotImplementedError`.
- You should manually verify event equivalence and market rules before any real-world decisions.

## Limitations

- REST polling only (no websocket market microstructure)
- simplified fee abstraction via basis points
- no portfolio optimization across many opportunities
- no real exchange auth flow in MVP

## Roadmap (for later, not included now)

1. Add websocket streaming adapters
2. Add richer ontology/entity linker for matching
3. Add calibration/backtesting against historical snapshots
4. Add execution adapter interfaces + risk engine
5. Add live execution implementation in a separate guarded package

## Assumptions and API note

Assumptions made for MVP stability:
- upstream endpoint payloads may vary by environment/version
- adapters map defensively and gracefully fallback to mock data
- if specific fields change, update only adapter mapping modules (`adapters/polymarket.py`, `adapters/kalshi.py`) without touching core engine logic
