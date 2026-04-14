import sys
from prediction_market_arb.config import get_settings
from prediction_market_arb.adapters.kalshi import KalshiAdapter
from prediction_market_arb.adapters.predictit import PredictItAdapter
from prediction_market_arb.adapters.polymarket import PolymarketAdapter
from prediction_market_arb.services.scanner import ScannerService

settings = get_settings()
settings.max_settlement_days = 0 
settings.adaptive_match_fallback_enabled = False
settings.match_confidence_threshold = 0.85

adapters = [PolymarketAdapter(settings), PredictItAdapter(settings), KalshiAdapter(settings)]
scanner = ScannerService(settings, adapters, None, [])
markets = scanner.fetch_all()
candidates = scanner._build_candidates(markets, persist=False)
from prediction_market_arb.engine.filters import filter_candidates_with_diagnostics
filtered, diagnostics = filter_candidates_with_diagnostics(candidates, threshold=0.85, strict_mode=False, strict_threshold=0.85, allow_implausible_matches=False)

from prediction_market_arb.engine.arbitrage import assess_complement_arb
all_opps = []
for c in filtered:
    all_opps.extend(assess_complement_arb(c, settings.slippage_bps))

print(f"Candidates at 0.85: {len(filtered)}")
good_opps = [o for o in all_opps if o.max_size_estimate > 0 and o.breakdown.net_edge_percentage > 0]
good_opps = sorted(good_opps, key=lambda x: x.breakdown.net_edge_percentage, reverse=True)

print(f"Executables: {len(good_opps)}")
for o in good_opps:
    yes_m = o.candidate.market_a if o.candidate.market_a.platform == o.buy_yes_on_platform else o.candidate.market_b
    no_m = o.candidate.market_a if o.candidate.market_a.platform == o.buy_no_on_platform else o.candidate.market_b
    print(f"Edge: {o.breakdown.net_edge_percentage:.4f} Size: {o.max_size_estimate:.4f} YES:{yes_m.platform}:{yes_m.title} NO:{no_m.platform}:{no_m.title}")

