"""Main scanner service orchestrating fetch/match/arbitrage."""

from __future__ import annotations

import logging
from itertools import combinations, product

from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.alerts.base import AlertSink
from prediction_market_arb.config import Settings
from prediction_market_arb.engine.arbitrage import assess_complement_arb, evaluate_complement_arb
from prediction_market_arb.engine.filters import filter_candidates
from prediction_market_arb.engine.paper_trader import simulate_opportunity
from prediction_market_arb.matching.scorer import score_match
from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate, MatchExplanation
from prediction_market_arb.models.opportunity import ArbitrageOpportunity
from prediction_market_arb.services.snapshotter import persist_markets
from prediction_market_arb.storage.repository import Repository
from prediction_market_arb.utils.time import utc_now

logger = logging.getLogger(__name__)


class ScannerService:
    """Coordinates full scan lifecycle."""

    def __init__(
        self,
        settings: Settings,
        adapters: list[MarketDataAdapter],
        repo: Repository,
        alert_sinks: list[AlertSink],
    ) -> None:
        self.settings = settings
        self.adapters = adapters
        self.repo = repo
        self.alert_sinks = alert_sinks

    def fetch_all(self) -> dict[str, list[NormalizedMarket]]:
        """Fetch markets from each enabled source adapter."""

        result: dict[str, list[NormalizedMarket]] = {}
        for adapter in self.adapters:
            markets = adapter.fetch_markets(self.settings.max_markets_per_source)
            result[adapter.name] = markets
            logger.info("Fetched %s markets from %s", len(markets), adapter.name)
        return result

    def run_scan(self, paper_trade: bool = False) -> list[ArbitrageOpportunity]:
        """Run one complete scan cycle."""

        run = self.repo.create_scanner_run(utc_now())
        try:
            source_markets = self.fetch_all()
            all_markets = [m for markets in source_markets.values() for m in markets]
            persist_markets(self.repo, all_markets)

            opportunities = self._scan_opportunities(source_markets)
            for opp in opportunities:
                row = self.repo.store_opportunity(opp)
                if paper_trade:
                    trade = simulate_opportunity(opp)
                    self.repo.store_paper_trade(row.id, trade)
                for sink in self.alert_sinks:
                    sink.send(opp)

            self.repo.finish_scanner_run(run, utc_now(), "success")
            return opportunities
        except Exception:  # noqa: BLE001
            self.repo.finish_scanner_run(run, utc_now(), "failed")
            raise

    def run_dual_scan(
        self,
        paper_trade: bool = False,
        speculative_confidence_floor: float = 0.65,
        send_speculative_alerts: bool = False,
    ) -> tuple[list[ArbitrageOpportunity], list[ArbitrageOpportunity]]:
        """Run one scan cycle and split results into confirmed vs speculative feeds."""

        run = self.repo.create_scanner_run(utc_now())
        try:
            source_markets = self.fetch_all()
            all_markets = [m for markets in source_markets.values() for m in markets]
            persist_markets(self.repo, all_markets)

            candidates = self._build_candidates(source_markets, persist=True)
            confidence_threshold = (
                self.settings.strict_match_confidence_threshold
                if self.settings.strict_mode
                else self.settings.match_confidence_threshold
            )
            confirmed_candidates = [
                c for c in candidates if c.explanation.score >= confidence_threshold
            ]
            speculative_candidates = [
                c
                for c in candidates
                if speculative_confidence_floor <= c.explanation.score < confidence_threshold
            ]

            confirmed: list[ArbitrageOpportunity] = []
            for candidate in confirmed_candidates:
                confirmed.extend(
                    evaluate_complement_arb(
                        candidate,
                        slippage_bps=self.settings.slippage_bps,
                        min_net_edge=self.settings.min_net_edge,
                    )
                )

            speculative: list[ArbitrageOpportunity] = []
            for candidate in speculative_candidates:
                evaluated = evaluate_complement_arb(
                    candidate,
                    slippage_bps=self.settings.slippage_bps,
                    min_net_edge=self.settings.min_net_edge,
                )
                for opp in evaluated:
                    warnings = list(opp.warnings)
                    warnings.append("SPECULATIVE: low-confidence event equivalence")
                    speculative.append(opp.model_copy(update={"warnings": warnings}))

            if self.settings.enable_intra_market_arb:
                confirmed.extend(self._scan_intra_market_opportunities(source_markets))

            for opp in confirmed:
                row = self.repo.store_opportunity(opp)
                if paper_trade:
                    trade = simulate_opportunity(opp)
                    self.repo.store_paper_trade(row.id, trade)
                for sink in self.alert_sinks:
                    sink.send(opp)

            for opp in speculative:
                row = self.repo.store_opportunity(opp)
                if paper_trade:
                    trade = simulate_opportunity(opp)
                    self.repo.store_paper_trade(row.id, trade)
                if send_speculative_alerts:
                    for sink in self.alert_sinks:
                        sink.send(opp)

            self.repo.finish_scanner_run(run, utc_now(), "success")
            return confirmed, speculative
        except Exception:  # noqa: BLE001
            self.repo.finish_scanner_run(run, utc_now(), "failed")
            raise

    def _scan_opportunities(
        self, source_markets: dict[str, list[NormalizedMarket]]
    ) -> list[ArbitrageOpportunity]:
        candidates = self._build_candidates(source_markets, persist=True)

        filtered = filter_candidates(
            candidates,
            threshold=self.settings.match_confidence_threshold,
            strict_mode=self.settings.strict_mode,
            strict_threshold=self.settings.strict_match_confidence_threshold,
            allow_implausible_matches=self.settings.allow_implausible_matches,
        )

        opportunities: list[ArbitrageOpportunity] = []
        for candidate in filtered:
            opportunities.extend(
                evaluate_complement_arb(
                    candidate,
                    slippage_bps=self.settings.slippage_bps,
                    min_net_edge=self.settings.min_net_edge,
                )
            )

        if self.settings.enable_intra_market_arb:
            opportunities.extend(self._scan_intra_market_opportunities(source_markets))

        return opportunities

    def _scan_intra_market_opportunities(
        self, source_markets: dict[str, list[NormalizedMarket]]
    ) -> list[ArbitrageOpportunity]:
        """Evaluate YES/NO mispricing inside individual markets."""

        opportunities: list[ArbitrageOpportunity] = []
        for markets in source_markets.values():
            for market in markets:
                if market.best_yes_ask is None or market.best_no_ask is None:
                    continue

                synthetic_candidate = MatchCandidate(
                    market_a=market,
                    market_b=market,
                    explanation=MatchExplanation(
                        score=1.0,
                        signals={"intra_market": 1.0},
                        warnings=["Intra-market YES/NO pricing check"],
                    ),
                    manual_review_recommended=False,
                )

                evaluated = evaluate_complement_arb(
                    synthetic_candidate,
                    slippage_bps=self.settings.slippage_bps,
                    min_net_edge=self.settings.min_net_edge,
                )
                if evaluated:
                    # same-market candidates produce mirrored duplicate legs; keep one.
                    opportunities.append(evaluated[0])

        return opportunities

    def _build_candidates(
        self,
        source_markets: dict[str, list[NormalizedMarket]],
        persist: bool,
    ) -> list[MatchCandidate]:
        platforms = sorted(source_markets.keys())
        if len(platforms) < 2:
            return []

        candidates = []
        for left_platform, right_platform in combinations(platforms, 2):
            for left, right in product(source_markets[left_platform], source_markets[right_platform]):
                candidate = score_match(left, right)
                if persist:
                    self.repo.store_match_candidate(candidate)
                candidates.append(candidate)
        return candidates

    def find_near_misses(self, limit: int = 10) -> list[ArbitrageOpportunity]:
        """Return highest-edge opportunities that fail edge threshold."""

        source_markets = self.fetch_all()
        platforms = sorted(source_markets.keys())
        if len(platforms) < 2:
            return []

        candidates = []
        for left_platform, right_platform in combinations(platforms, 2):
            for left, right in product(source_markets[left_platform], source_markets[right_platform]):
                candidate = score_match(left, right)
                candidates.append(candidate)

        filtered = filter_candidates(
            candidates,
            threshold=self.settings.match_confidence_threshold,
            strict_mode=self.settings.strict_mode,
            strict_threshold=self.settings.strict_match_confidence_threshold,
            allow_implausible_matches=self.settings.allow_implausible_matches,
        )

        assessments: list[ArbitrageOpportunity] = []
        for candidate in filtered:
            assessments.extend(assess_complement_arb(candidate, self.settings.slippage_bps))

        near_misses = [
            opp
            for opp in assessments
            if 0 < opp.breakdown.net_edge_percentage < self.settings.min_net_edge
        ]
        near_misses.sort(key=lambda opp: opp.breakdown.net_edge_percentage, reverse=True)
        return near_misses[:limit]

    def find_top_candidates(self, limit: int = 10, min_score: float = 0.5) -> list[MatchCandidate]:
        """Return top plausible cross-platform candidates by confidence score."""

        source_markets = self.fetch_all()
        candidates = self._build_candidates(source_markets, persist=False)
        filtered = filter_candidates(
            candidates,
            threshold=min_score,
            strict_mode=False,
            strict_threshold=self.settings.strict_match_confidence_threshold,
            allow_implausible_matches=self.settings.allow_implausible_matches,
        )
        filtered.sort(key=lambda row: row.explanation.score, reverse=True)
        return filtered[:limit]
