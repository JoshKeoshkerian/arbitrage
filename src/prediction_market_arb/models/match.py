"""Market matching models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from prediction_market_arb.models.market import NormalizedMarket


class MatchExplanation(BaseModel):
    """Explainability payload for matching confidence."""

    score: float = Field(ge=0.0, le=1.0)
    signals: dict[str, float]
    warnings: list[str] = Field(default_factory=list)


class MatchCandidate(BaseModel):
    """Two-platform market equivalence candidate."""

    market_a: NormalizedMarket
    market_b: NormalizedMarket
    explanation: MatchExplanation
    manual_review_recommended: bool = False
