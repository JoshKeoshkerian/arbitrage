import sys
from prediction_market_arb.config import get_settings
from prediction_market_arb.adapters.kalshi import KalshiAdapter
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
if settings.enable_kalshi:
    adapters.append(KalshiAdapter(settings))
if settings.enable_predictit:
    adapters.append(PredictItAdapter(settings))

scanner = ScannerService(settings, adapters, None, [])
source_markets = scanner.fetch_all()
candidates = scanner._build_candidates(source_markets, persist=False)
filtered, diagnostics = filter_candidates_with_diagnostics(candidates, threshold=0.55, strict_mode=False, strict_threshold=0.85, allow_implausible_matches=False)

all_opps = []
for c in filtered:
    all_opps.extend(assess_complement_arb(c, settings.slippage_bps))

good_opps = [o for o in all_opps if o.breakdown.net_edge_percentage > 0 and o.max_size_estimate > 0]
good_opps = sorted(good_opps, key=lambda x: x.breakdown.net_edge_percentage, reverse=True)

print(f"Total evaluated candidates: {len(filtered)}")
print(f"Total evaluated opps (2 dirs each): {len(all_opps)}")
print(f"Opps with edge > 0 and size > 0: {len(good_opps)}")

for o in good_opps:
    print(f"Edge: {o.breakdown.net_edge_percentage:.4f}, size: {o.max_size_estimate:.4f}, {o.buy_yes_on_platform} vs {o.buy_no_on_platform}, YES: {o.candidate.market_a.market_id}, NO: {o.candidate.market_b.market_id}")
