from __future__ import annotations

from prediction_market_arb.config import get_settings


def test_config_loading(env_setup: str) -> None:
    settings = get_settings()
    assert settings.database_url.endswith("test.db")
    assert settings.safe_mode is True
    assert settings.paper_trading_enabled is True
