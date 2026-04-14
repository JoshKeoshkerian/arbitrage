from __future__ import annotations

from prediction_market_arb.engine.sizing import max_size_from_depth, size_weighted_expected_profit


def test_size_functions() -> None:
    assert max_size_from_depth(20, 5) == 5
    assert size_weighted_expected_profit(0.02, 100) == 2.0
    assert size_weighted_expected_profit(-0.02, 100) == 0.0
