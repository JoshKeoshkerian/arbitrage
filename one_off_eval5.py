import sys
from prediction_market_arb.config import get_settings
from prediction_market_arb.adapters.predictit import PredictItAdapter
from prediction_market_arb.adapters.polymarket import PolymarketAdapter
from prediction_market_arb.services.scanner import ScannerService
from prediction_market_arb.engine.filters import filter_candidates_with_diagnostics
from prediction_market_arb.engine.arbitrage import assess_complement_arb

settings = get_settings()
settings.max_settlement_days = 0

adapters = []
if settings.enable_polymarket:
    adapters.append(PolymarketAdapter(settings))
if settings.enable_predictit:
    adapters.append(PredictItAdapter(settings))

scanner = ScannerService(settings, adapters, None, [])
source_markets = scanner.fetch_all()
candidates = scanner._build_candidates(source_markets, persist=False)
filtered, diagnostics = filter_candidates_with_diagnostics(candidates, threshold=0.55, strict_mode=False, strict_threshold=0.85, allow_implausible_matches=False)

all_opps = []
for c in filtered:
    all_opps.extend(assess_complement_arb(c, settings.slippage_bps))

print("Top 10 by gross edge WITH size > 0:")
all_opps = sorted([o for o in all_opps if o.max_size_estimate > 0], key=lambda x: x.breakdown.net_edge_percentage, reverse=True)

if not all_opps:
    print("NO OPPS WITH SIZE > 0")

for o in all_opps[:10]:
    yes_m = o.candidate.market_a if o.candidate.market_a.platform == o.buy_yes_on_platform else o.candidate.market_b
    no_m = o.candidate.market_a if o.candidate.market_a.platform == o.buy_no_on_platform else o.candidate.market_b
    print(f"Gross: {o.breakdown.gross_edge:.4f}, Net: {o.breakdown.net_edge_percentage:.4f}, Size: {o.max_size_estimate:.4f}, YES:{yes_m.platform} ask={yes_m.best_yes_ask}/{yes_m.yes_depth}, NO:{no_m.platform} ask={no_m.best_no_ask}/{no_m.no_depth}")

