"""Repository for persistence operations."""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.models.match import MatchCandidate
from prediction_market_arb.models.opportunity import ArbitrageOpportunity
from prediction_market_arb.models.simulation import PaperTradeResult
from prediction_market_arb.storage.tables import (
    MatchCandidateRow,
    NormalizedMarketRow,
    OpportunityRow,
    PaperTradeRow,
    RawSnapshot,
    ScannerRun,
)


class Repository:
    """Persistence operations for scanner outputs."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_scanner_run(self, started_at: datetime) -> ScannerRun:
        """Start scan run row."""

        row = ScannerRun(started_at=started_at, finished_at=started_at, status="running")
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return row

    def finish_scanner_run(self, run: ScannerRun, finished_at: datetime, status: str) -> None:
        """Finalize scan run row."""

        run.finished_at = finished_at
        run.status = status
        self.session.add(run)
        self.session.commit()

    def store_market_snapshot(self, market: NormalizedMarket) -> None:
        """Store raw + normalized market data."""

        raw = RawSnapshot(
            platform=market.platform,
            market_id=market.market_id,
            fetched_at=market.fetched_at,
            payload_json=json.dumps(market.raw_payload),
        )
        normalized = NormalizedMarketRow(
            platform=market.platform,
            market_id=market.market_id,
            title=market.title,
            category=market.category,
            status=market.status,
            best_yes_ask=market.best_yes_ask,
            best_no_ask=market.best_no_ask,
            yes_depth=market.yes_depth,
            no_depth=market.no_depth,
            fetched_at=market.fetched_at,
        )
        self.session.add(raw)
        self.session.add(normalized)
        self.session.commit()

    def store_match_candidate(self, candidate: MatchCandidate) -> MatchCandidateRow:
        """Store candidate row."""

        row = MatchCandidateRow(
            market_a_platform=candidate.market_a.platform,
            market_a_id=candidate.market_a.market_id,
            market_b_platform=candidate.market_b.platform,
            market_b_id=candidate.market_b.market_id,
            confidence_score=candidate.explanation.score,
            explanation_json=candidate.explanation.model_dump_json(),
        )
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return row

    def store_opportunity(self, opportunity: ArbitrageOpportunity) -> OpportunityRow:
        """Persist arbitrage opportunity and return row."""

        row = OpportunityRow(
            buy_yes_on_platform=opportunity.buy_yes_on_platform,
            buy_no_on_platform=opportunity.buy_no_on_platform,
            net_edge_percentage=opportunity.breakdown.net_edge_percentage,
            unit_profit=opportunity.breakdown.net_unit_profit,
            max_size_estimate=opportunity.max_size_estimate,
            confidence_score=opportunity.candidate.explanation.score,
            warnings="; ".join(opportunity.warnings),
        )
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return row

    def store_paper_trade(self, opportunity_id: int, trade: PaperTradeResult) -> None:
        """Persist simulated trade result."""

        row = PaperTradeRow(
            opportunity_id=opportunity_id,
            complete=1 if trade.complete else 0,
            expected_pnl=trade.expected_pnl,
        )
        self.session.add(row)
        self.session.commit()

    def list_recent_opportunities(self, limit: int = 20) -> list[OpportunityRow]:
        """List latest opportunities."""

        stmt = select(OpportunityRow).order_by(OpportunityRow.id.desc()).limit(limit)
        return list(self.session.scalars(stmt))
