"""Snapshotting service."""

from __future__ import annotations

from prediction_market_arb.models.market import NormalizedMarket
from prediction_market_arb.storage.repository import Repository


def persist_markets(repo: Repository, markets: list[NormalizedMarket]) -> None:
    """Store fetched markets."""

    for market in markets:
        repo.store_market_snapshot(market)
