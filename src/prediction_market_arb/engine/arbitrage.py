"""Arbitrage calculation logic."""

from __future__ import annotations

from prediction_market_arb.engine.sizing import max_size_from_depth, size_weighted_expected_profit
from prediction_market_arb.models.match import MatchCandidate
from prediction_market_arb.models.opportunity import ArbitrageOpportunity, OpportunityBreakdown


class FeeModelCalculator:
    """Fee model abstraction supporting per-platform overrides."""

    def fee_for(self, fee_bps: int, unit_cost: float) -> float:
        """Calculate fee from basis points and unit cost."""

        return unit_cost * (fee_bps / 10_000)


def slipped_leg_cost(ask: float, slippage_bps: int) -> float:
    """Apply slippage to one executable ask price."""

    slip = 1 + slippage_bps / 10_000
    return ask * slip


def gross_unit_cost(yes_ask: float, no_ask: float, slippage_bps: int) -> float:
    """Gross cost including slippage assumption for both legs."""

    return slipped_leg_cost(yes_ask, slippage_bps) + slipped_leg_cost(no_ask, slippage_bps)


def fee_adjusted_unit_cost(
    yes_leg_cost: float,
    no_leg_cost: float,
    yes_fee_bps: int,
    no_fee_bps: int,
    fee_calc: FeeModelCalculator,
) -> float:
    """Add both-leg fees to gross cost."""

    return (
        yes_leg_cost
        + no_leg_cost
        + fee_calc.fee_for(yes_fee_bps, yes_leg_cost)
        + fee_calc.fee_for(no_fee_bps, no_leg_cost)
    )


def net_unit_profit(fee_adjusted_cost: float) -> float:
    """Net locked unit payoff for complement pair assuming equivalence."""

    return 1.0 - fee_adjusted_cost


def net_edge_percentage(unit_profit: float, fee_adjusted_cost_value: float) -> float:
    """Return ROI on capital for one locked complement unit.

    Example: 0.02 means a 2% return on the fee-adjusted capital required,
    not an absolute $0.02 spread per unit.
    """

    if fee_adjusted_cost_value <= 0:
        return 0.0
    return unit_profit / fee_adjusted_cost_value


def evaluate_complement_arb(
    candidate: MatchCandidate,
    slippage_bps: int,
    min_net_edge: float,
    min_net_unit_profit: float = 0.0,
) -> list[ArbitrageOpportunity]:
    """Evaluate both directions for YES/NO cross-platform complement arb.

    Filtering keeps opportunities that pass both ROI (`min_net_edge`) and
    absolute unit-profit (`min_net_unit_profit`) thresholds.
    """

    return [
        opp
        for opp in assess_complement_arb(candidate, slippage_bps)
        if opp.breakdown.net_edge_percentage >= min_net_edge
        and opp.breakdown.net_unit_profit >= min_net_unit_profit
    ]


def assess_complement_arb(
    candidate: MatchCandidate,
    slippage_bps: int,
) -> list[ArbitrageOpportunity]:
    """Assess both directions and return scored opportunities without threshold filtering."""

    opportunities: list[ArbitrageOpportunity] = []
    fee_calc = FeeModelCalculator()

    directions = [
        (candidate.market_a, candidate.market_b),
        (candidate.market_b, candidate.market_a),
    ]

    for yes_market, no_market in directions:
        if yes_market.best_yes_ask is None or no_market.best_no_ask is None:
            continue

        yes_leg_cost = slipped_leg_cost(yes_market.best_yes_ask, slippage_bps)
        no_leg_cost = slipped_leg_cost(no_market.best_no_ask, slippage_bps)
        gross = yes_leg_cost + no_leg_cost
        yes_fee = fee_calc.fee_for(yes_market.fee_model.fee_bps, yes_leg_cost)
        no_fee = fee_calc.fee_for(no_market.fee_model.fee_bps, no_leg_cost)
        adjusted = fee_adjusted_unit_cost(
            yes_leg_cost,
            no_leg_cost,
            yes_market.fee_model.fee_bps,
            no_market.fee_model.fee_bps,
            fee_calc,
        )
        unit_profit = net_unit_profit(adjusted)
        edge = net_edge_percentage(unit_profit, adjusted)
        max_size = max_size_from_depth(yes_market.yes_depth, no_market.no_depth)
        size = max_size
        expected = size_weighted_expected_profit(unit_profit, size)

        warnings = list(candidate.explanation.warnings)
        if candidate.manual_review_recommended:
            warnings.append("Manual review recommended: event equivalence uncertain")

        opportunities.append(
            ArbitrageOpportunity(
                candidate=candidate,
                buy_yes_on_platform=yes_market.platform,
                buy_no_on_platform=no_market.platform,
                yes_ask=yes_market.best_yes_ask,
                no_ask=no_market.best_no_ask,
                slippage_bps=slippage_bps,
                size=size,
                max_size_estimate=max_size,
                breakdown=OpportunityBreakdown(
                    yes_leg_cost=yes_leg_cost,
                    no_leg_cost=no_leg_cost,
                    yes_leg_fee=yes_fee,
                    no_leg_fee=no_fee,
                    total_fees=yes_fee + no_fee,
                    gross_unit_cost=gross,
                    fee_adjusted_unit_cost=adjusted,
                    gross_edge=1 - gross,
                    net_unit_profit=unit_profit,
                    net_edge_percentage=edge,
                ),
                warnings=warnings,
            )
        )
        _ = expected

    return opportunities
