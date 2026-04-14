"""Main scanner service orchestrating fetch/match/arbitrage."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from itertools import combinations, product

from prediction_market_arb.adapters.base import MarketDataAdapter
from prediction_market_arb.alerts.base import AlertSink
from prediction_market_arb.config import Settings
from prediction_market_arb.engine.arbitrage import assess_complement_arb, evaluate_complement_arb
from prediction_market_arb.engine.filters import filter_candidates, filter_candidates_with_diagnostics
from prediction_market_arb.engine.paper_trader import simulate_opportunity
from prediction_market_arb.matching.scorer import score_match
from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate, MatchExplanation
from prediction_market_arb.models.opportunity import ArbitrageOpportunity
from prediction_market_arb.services.snapshotter import persist_markets
from prediction_market_arb.storage.repository import Repository
from prediction_market_arb.utils.time import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OpportunityFunnelSummary:
    """Diagnostics for the profitability stage of the scanner funnel."""

    raw_assessed: int
    evaluate_survivors: int
    profitable_before_threshold: int
    near_misses: int
    missing_ask_rejections: int
    low_size_rejections: int
    rejected_min_unit_profit: int
    gross_positive_but_net_nonpositive: int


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
            if adapter.name in result:
                raise ValueError(
                    f"Duplicate adapter name detected: {adapter.name}. "
                    "Adapter names must be unique to avoid overwriting source markets."
                )

            markets = adapter.fetch_markets(self.settings.max_markets_per_source)
            result[adapter.name] = markets
            logger.info("Fetched %s markets from %s", len(markets), adapter.name)
            if not markets:
                logger.warning("Adapter %s returned zero markets", adapter.name)
            elif len(markets) == self.settings.max_markets_per_source:
                logger.info(
                    "Adapter %s hit MAX_MARKETS_PER_SOURCE=%s; cross-platform overlap may be truncated",
                    adapter.name,
                    self.settings.max_markets_per_source,
                )

        total_markets = sum(len(markets) for markets in result.values())
        logger.info(
            "Fetch summary: adapters=%s distinct_platforms=%s total_markets=%s",
            len(self.adapters),
            len(result),
            total_markets,
        )
        if len(result) < 2:
            logger.warning(
                "Need at least two distinct platforms for cross-platform arbitrage; current=%s",
                len(result),
            )
        return result

    def run_scan(self, paper_trade: bool = False) -> list[ArbitrageOpportunity]:
        """Run one complete scan cycle."""

        run = self.repo.create_scanner_run(utc_now())
        try:
            source_markets = self.fetch_all()
            all_markets = [m for markets in source_markets.values() for m in markets]
            persist_markets(self.repo, all_markets)
            logger.info(
                "Scan config: strict_mode=%s match_threshold=%.3f min_net_edge=%.3f min_net_unit_profit=%.4f slippage_bps=%s",
                self.settings.strict_mode,
                self.settings.strict_match_confidence_threshold
                if self.settings.strict_mode
                else self.settings.match_confidence_threshold,
                self.settings.min_net_edge,
                self.settings.min_net_unit_profit,
                self.settings.slippage_bps,
            )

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
            plausible_candidates, candidate_diag = filter_candidates_with_diagnostics(
                candidates,
                threshold=speculative_confidence_floor,
                strict_mode=False,
                strict_threshold=self.settings.strict_match_confidence_threshold,
                allow_implausible_matches=self.settings.allow_implausible_matches,
            )
            logger.info(
                "Dual-scan candidate funnel: raw=%s score_pass=%s plausible_pass=%s rejected_low_score=%s rejected_implausible=%s",
                candidate_diag.total_candidates,
                candidate_diag.score_passed,
                candidate_diag.plausible_passed,
                candidate_diag.rejected_low_score,
                candidate_diag.rejected_implausible,
            )
            confirmed_candidates = [
                c for c in plausible_candidates if c.explanation.score >= confidence_threshold
            ]
            speculative_candidates = [
                c
                for c in plausible_candidates
                if speculative_confidence_floor <= c.explanation.score < confidence_threshold
            ]
            logger.info(
                "Dual-scan split: confirmed_candidates=%s speculative_candidates=%s confidence_threshold=%.3f speculative_floor=%.3f",
                len(confirmed_candidates),
                len(speculative_candidates),
                confidence_threshold,
                speculative_confidence_floor,
            )
            self._log_top_candidates(confirmed_candidates, label="dual-confirmed-candidates")
            self._log_top_candidates(speculative_candidates, label="dual-speculative-candidates")

            confirmed, confirmed_near_misses, confirmed_summary = self._evaluate_candidates_with_diagnostics(
                confirmed_candidates,
                label="dual-confirmed",
            )

            speculative_raw, speculative_near_misses, speculative_summary = (
                self._evaluate_candidates_with_diagnostics(
                    speculative_candidates,
                    label="dual-speculative",
                )
            )
            speculative: list[ArbitrageOpportunity] = []
            for opp in speculative_raw:
                warnings = list(opp.warnings)
                warnings.append("SPECULATIVE: low-confidence event equivalence")
                speculative.append(opp.model_copy(update={"warnings": warnings}))

            logger.info(
                "Dual-scan opportunity summary: confirmed=%s speculative=%s confirmed_near_misses=%s speculative_near_misses=%s",
                len(confirmed),
                len(speculative),
                len(confirmed_near_misses),
                len(speculative_near_misses),
            )
            logger.info(
                "Dual-scan thresholds: min_net_edge=%.4f (ROI on capital), min_net_unit_profit=%.4f",
                self.settings.min_net_edge,
                self.settings.min_net_unit_profit,
            )
            self._log_top_opportunities(confirmed, "dual-confirmed-opportunities")
            self._log_top_opportunities(speculative, "dual-speculative-opportunities")
            self._log_top_opportunities(confirmed_near_misses, "dual-confirmed-near-misses")
            self._log_top_opportunities(speculative_near_misses, "dual-speculative-near-misses")
            _ = confirmed_summary
            _ = speculative_summary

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
        self._log_top_candidates(candidates, label="raw-candidates")

        filtered, diagnostics = filter_candidates_with_diagnostics(
            candidates,
            threshold=self.settings.match_confidence_threshold,
            strict_mode=self.settings.strict_mode,
            strict_threshold=self.settings.strict_match_confidence_threshold,
            allow_implausible_matches=self.settings.allow_implausible_matches,
        )
        logger.info(
            "Candidate funnel: raw=%s score_pass=%s plausible_pass=%s rejected_low_score=%s rejected_implausible=%s",
            diagnostics.total_candidates,
            diagnostics.score_passed,
            diagnostics.plausible_passed,
            diagnostics.rejected_low_score,
            diagnostics.rejected_implausible,
        )
        self._log_top_candidates(filtered, label="filtered-candidates")

        opportunities, near_misses, summary = self._evaluate_candidates_with_diagnostics(
            filtered,
            label="main",
        )
        logger.info(
            "Main scan profitability summary: assessed=%s evaluate_survivors=%s accepted=%s near_misses=%s",
            summary.raw_assessed,
            summary.evaluate_survivors,
            len(opportunities),
            summary.near_misses,
        )
        logger.info(
            "Main scan rejection detail: missing_asks=%s low_size=%s rejected_min_unit_profit=%s gross_positive_but_net_nonpositive=%s",
            summary.missing_ask_rejections,
            summary.low_size_rejections,
            summary.rejected_min_unit_profit,
            summary.gross_positive_but_net_nonpositive,
        )
        self._log_top_opportunities(near_misses, label="main-near-misses")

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
                    min_net_unit_profit=self.settings.min_net_unit_profit,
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
            logger.warning(
                "Candidate generation skipped: need >=2 platforms, found %s (%s)",
                len(platforms),
                ", ".join(platforms) if platforms else "none",
            )
            return []

        candidates = []
        for left_platform, right_platform in combinations(platforms, 2):
            for left, right in product(source_markets[left_platform], source_markets[right_platform]):
                candidate = score_match(left, right)
                if persist:
                    self.repo.store_match_candidate(candidate)
                candidates.append(candidate)
        logger.info(
            "Built %s raw cross-platform candidate pairs from %s platforms",
            len(candidates),
            len(platforms),
        )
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
            and opp.breakdown.net_unit_profit >= self.settings.min_net_unit_profit
        ]
        near_misses.sort(key=lambda opp: opp.breakdown.net_edge_percentage, reverse=True)
        return near_misses[:limit]

    def find_top_raw_assessments(
        self,
        limit: int = 10,
        min_score: float = 0.5,
    ) -> list[ArbitrageOpportunity]:
        """Return top raw assessed opportunities before min edge filtering."""

        source_markets = self.fetch_all()
        candidates = self._build_candidates(source_markets, persist=False)
        filtered = filter_candidates(
            candidates,
            threshold=min_score,
            strict_mode=False,
            strict_threshold=self.settings.strict_match_confidence_threshold,
            allow_implausible_matches=self.settings.allow_implausible_matches,
        )

        assessments: list[ArbitrageOpportunity] = []
        for candidate in filtered:
            assessments.extend(assess_complement_arb(candidate, self.settings.slippage_bps))

        assessments.sort(
            key=lambda opp: (
                opp.breakdown.net_edge_percentage,
                opp.breakdown.net_unit_profit,
            ),
            reverse=True,
        )
        return assessments[:limit]

    def summarize_candidate_funnel(self, threshold: float | None = None) -> dict[str, int]:
        """Return score/plausibility rejection counts for quick diagnostics."""

        source_markets = self.fetch_all()
        candidates = self._build_candidates(source_markets, persist=False)
        target = (
            threshold
            if threshold is not None
            else (
                self.settings.strict_match_confidence_threshold
                if self.settings.strict_mode
                else self.settings.match_confidence_threshold
            )
        )
        _filtered, diagnostics = filter_candidates_with_diagnostics(
            candidates,
            threshold=target,
            strict_mode=False,
            strict_threshold=self.settings.strict_match_confidence_threshold,
            allow_implausible_matches=self.settings.allow_implausible_matches,
        )
        return {
            "raw_candidates": diagnostics.total_candidates,
            "score_passed": diagnostics.score_passed,
            "plausible_passed": diagnostics.plausible_passed,
            "rejected_low_score": diagnostics.rejected_low_score,
            "rejected_implausible": diagnostics.rejected_implausible,
        }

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

    def _evaluate_candidates_with_diagnostics(
        self,
        candidates: list[MatchCandidate],
        label: str,
    ) -> tuple[list[ArbitrageOpportunity], list[ArbitrageOpportunity], OpportunityFunnelSummary]:
        raw_assessments: list[ArbitrageOpportunity] = []
        evaluate_survivors: list[ArbitrageOpportunity] = []
        missing_ask_rejections = 0

        for candidate in candidates:
            for yes_market, no_market in (
                (candidate.market_a, candidate.market_b),
                (candidate.market_b, candidate.market_a),
            ):
                if yes_market.best_yes_ask is None or no_market.best_no_ask is None:
                    missing_ask_rejections += 1

            assessed = assess_complement_arb(candidate, self.settings.slippage_bps)
            raw_assessments.extend(assessed)
            evaluate_survivors.extend(
                evaluate_complement_arb(
                    candidate,
                    slippage_bps=self.settings.slippage_bps,
                    min_net_edge=self.settings.min_net_edge,
                    min_net_unit_profit=0.0,
                )
            )

        low_size_rejections = len(
            [opp for opp in raw_assessments if opp.max_size_estimate <= 0]
        )
        profitable_before_threshold = len(
            [opp for opp in raw_assessments if opp.breakdown.net_unit_profit > 0]
        )
        gross_positive_but_net_nonpositive = len(
            [
                opp
                for opp in raw_assessments
                if opp.breakdown.gross_edge > 0 and opp.breakdown.net_unit_profit <= 0
            ]
        )
        accepted = [
            opp
            for opp in evaluate_survivors
            if opp.breakdown.net_unit_profit >= self.settings.min_net_unit_profit
        ]
        rejected_min_unit_profit = len(evaluate_survivors) - len(accepted)
        near_misses = [
            opp
            for opp in raw_assessments
            if 0 < opp.breakdown.net_edge_percentage < self.settings.min_net_edge
            and opp.breakdown.net_unit_profit >= self.settings.min_net_unit_profit
        ]
        near_misses.sort(key=lambda opp: opp.breakdown.net_edge_percentage, reverse=True)

        summary = OpportunityFunnelSummary(
            raw_assessed=len(raw_assessments),
            evaluate_survivors=len(evaluate_survivors),
            profitable_before_threshold=profitable_before_threshold,
            near_misses=len(near_misses),
            missing_ask_rejections=missing_ask_rejections,
            low_size_rejections=low_size_rejections,
            rejected_min_unit_profit=rejected_min_unit_profit,
            gross_positive_but_net_nonpositive=gross_positive_but_net_nonpositive,
        )
        logger.info(
            "%s funnel: assessed=%s profitable_before_threshold=%s evaluate_survivors=%s accepted=%s near_misses=%s missing_asks=%s low_size=%s",
            label,
            summary.raw_assessed,
            summary.profitable_before_threshold,
            summary.evaluate_survivors,
            len(accepted),
            summary.near_misses,
            summary.missing_ask_rejections,
            summary.low_size_rejections,
        )
        return accepted, near_misses, summary

    def _log_top_candidates(self, candidates: list[MatchCandidate], label: str, limit: int = 5) -> None:
        if not candidates:
            logger.info("%s: no candidates", label)
            return

        for idx, candidate in enumerate(
            sorted(candidates, key=lambda c: c.explanation.score, reverse=True)[:limit],
            start=1,
        ):
            logger.info(
                "%s #%s score=%.3f %s:%s <> %s:%s",
                label,
                idx,
                candidate.explanation.score,
                candidate.market_a.platform,
                candidate.market_a.market_id,
                candidate.market_b.platform,
                candidate.market_b.market_id,
            )

    def _log_top_opportunities(
        self,
        opportunities: list[ArbitrageOpportunity],
        label: str,
        limit: int = 5,
    ) -> None:
        if not opportunities:
            logger.info("%s: no opportunities", label)
            return

        for idx, opp in enumerate(
            sorted(
                opportunities,
                key=lambda row: row.breakdown.net_edge_percentage,
                reverse=True,
            )[:limit],
            start=1,
        ):
            logger.info(
                "%s #%s edge=%.3f%% unit_profit=%.4f size=%.2f score=%.3f %s/%s",
                label,
                idx,
                opp.breakdown.net_edge_percentage * 100,
                opp.breakdown.net_unit_profit,
                opp.max_size_estimate,
                opp.candidate.explanation.score,
                opp.buy_yes_on_platform,
                opp.buy_no_on_platform,
            )
