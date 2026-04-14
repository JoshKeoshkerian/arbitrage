"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, HttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from prediction_market_arb.constants import DEFAULT_DB_PATH


class Settings(BaseSettings):
    """Global application settings."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    database_url: str = Field(default=DEFAULT_DB_PATH, alias="DATABASE_URL")
    polling_interval_seconds: int = Field(default=120, alias="POLLING_INTERVAL_SECONDS", ge=5)
    match_confidence_threshold: float = Field(
        default=0.85, alias="MATCH_CONFIDENCE_THRESHOLD", ge=0.0, le=1.0
    )
    strict_match_confidence_threshold: float = Field(
        default=0.95, alias="STRICT_MATCH_CONFIDENCE_THRESHOLD", ge=0.0, le=1.0
    )
    adaptive_match_fallback_enabled: bool = Field(
        default=True, alias="ADAPTIVE_MATCH_FALLBACK_ENABLED"
    )
    adaptive_match_fallback_floor: float = Field(
        default=0.60, alias="ADAPTIVE_MATCH_FALLBACK_FLOOR", ge=0.0, le=1.0
    )
    speculative_confidence_floor: float = Field(
        default=0.65, alias="SPECULATIVE_CONFIDENCE_FLOOR", ge=0.0, le=1.0
    )
    min_net_edge: float = Field(default=0.01, alias="MIN_NET_EDGE", ge=0.0)
    min_net_unit_profit: float = Field(default=0.0, alias="MIN_NET_UNIT_PROFIT", ge=0.0)
    min_executable_size: float = Field(default=0.01, alias="MIN_EXECUTABLE_SIZE", ge=0.0)
    max_settlement_days: int = Field(default=0, alias="MAX_SETTLEMENT_DAYS", ge=0)
    slippage_bps: int = Field(default=10, alias="SLIPPAGE_BPS", ge=0)
    default_fee_bps: int = Field(default=20, alias="DEFAULT_FEE_BPS", ge=0)
    discord_webhook_url: HttpUrl | None = Field(default=None, alias="DISCORD_WEBHOOK_URL")
    enable_polymarket: bool = Field(default=False, alias="ENABLE_POLYMARKET")
    enable_kalshi: bool = Field(default=True, alias="ENABLE_KALSHI")
    enable_predictit: bool = Field(default=True, alias="ENABLE_PREDICTIT")
    enable_intra_market_arb: bool = Field(default=True, alias="ENABLE_INTRA_MARKET_ARB")
    max_markets_per_source: int = Field(default=200, alias="MAX_MARKETS_PER_SOURCE", ge=1)
    safe_mode: bool = Field(default=True, alias="SAFE_MODE")
    strict_mode: bool = Field(default=False, alias="STRICT_MODE")
    allow_implausible_matches: bool = Field(default=False, alias="ALLOW_IMPLAUSIBLE_MATCHES")
    paper_trading_enabled: bool = Field(default=False, alias="PAPER_TRADING_ENABLED")
    use_full_cross_product_candidates: bool = Field(
        default=False, alias="USE_FULL_CROSS_PRODUCT_CANDIDATES"
    )
    max_candidates_per_market: int = Field(default=15, alias="MAX_CANDIDATES_PER_MARKET", ge=1)
    min_shared_tokens: int = Field(default=1, alias="MIN_SHARED_TOKENS", ge=0)
    enable_category_blocking: bool = Field(default=True, alias="ENABLE_CATEGORY_BLOCKING")
    enable_year_blocking: bool = Field(default=True, alias="ENABLE_YEAR_BLOCKING")
    enable_threshold_blocking: bool = Field(default=True, alias="ENABLE_THRESHOLD_BLOCKING")
    max_close_time_distance_hours: float = Field(
        default=168.0, alias="MAX_CLOSE_TIME_DISTANCE_HOURS", ge=0
    )
    kalshi_max_event_tickers_per_cycle: int = Field(
        default=30, alias="KALSHI_MAX_EVENT_TICKERS_PER_CYCLE", ge=1
    )
    kalshi_event_market_limit_per_ticker: int = Field(
        default=5, alias="KALSHI_EVENT_MARKET_LIMIT_PER_TICKER", ge=1
    )
    kalshi_max_consecutive_rate_limits: int = Field(
        default=8, alias="KALSHI_MAX_CONSECUTIVE_RATE_LIMITS", ge=1
    )
    http_timeout_seconds: float = Field(default=12.0, alias="HTTP_TIMEOUT_SECONDS", gt=0)
    http_max_retries: int = Field(default=3, alias="HTTP_MAX_RETRIES", ge=0)
    adapter_mock_mode: bool = Field(default=False, alias="ADAPTER_MOCK_MODE")
    kalshi_api_key_id: str | None = Field(default=None, alias="KALSHI_API_KEY_ID")
    kalshi_private_key_path: str | None = Field(default=None, alias="KALSHI_PRIVATE_KEY_PATH")

    @field_validator("discord_webhook_url", mode="before")
    @classmethod
    def blank_webhook_to_none(cls, value: object) -> object:
        """Treat blank webhook values as unset for local .env convenience."""

        if isinstance(value, str) and value.strip() == "":
            return None
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""

    return Settings()
