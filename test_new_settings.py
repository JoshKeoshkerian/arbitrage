import sys
from prediction_market_arb.config import get_settings
from prediction_market_arb.adapters.kalshi import KalshiAdapter
from prediction_market_arb.adapters.predictit import PredictItAdapter
from prediction_market_arb.adapters.polymarket import PolymarketAdapter
from prediction_market_arb.services.scanner import ScannerService
from prediction_market_arb.storage.db import make_engine, make_session_factory, init_db

settings = get_settings()
engine = make_engine(settings.database_url)
init_db(engine)

adapters = []
if settings.enable_polymarket: adapters.append(PolymarketAdapter(settings))
if settings.enable_predictit: adapters.append(PredictItAdapter(settings))
if settings.enable_kalshi: adapters.append(KalshiAdapter(settings))

scanner = ScannerService(settings, adapters, None, [])
markets = scanner.fetch_all()
opps = scanner._scan_opportunities(markets)

print(f"Total found opps: {len(opps)}")
for i, o in enumerate(sorted(opps, key=lambda x: x.breakdown.net_edge_percentage, reverse=True)[:5]):
    yes_m = o.candidate.market_a if o.candidate.market_a.platform == o.buy_yes_on_platform else o.candidate.market_b
    no_m = o.candidate.market_a if o.candidate.market_a.platform == o.buy_no_on_platform else o.candidate.market_b
    print(f"Edge: {o.breakdown.net_edge_percentage:.4f} Size: {o.max_size_estimate:.4f} SCORE: {o.candidate.explanation.score}")
    print(f"  YES: {yes_m.platform}:{yes_m.title} @ {yes_m.best_yes_ask}")
    print(f"  NO:  {no_m.platform}:{no_m.title} @ {no_m.best_no_ask}")

