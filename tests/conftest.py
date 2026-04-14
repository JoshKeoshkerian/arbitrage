from __future__ import annotations

from pathlib import Path

import pytest

from prediction_market_arb.config import get_settings


@pytest.fixture()
def env_setup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("ADAPTER_MOCK_MODE", "true")
    monkeypatch.setenv("SAFE_MODE", "true")
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")
    monkeypatch.setenv("ENABLE_POLYMARKET", "true")
    monkeypatch.setenv("ENABLE_KALSHI", "true")
    monkeypatch.setenv("ENABLE_PREDICTIT", "true")
    get_settings.cache_clear()
    return str(db_path)
