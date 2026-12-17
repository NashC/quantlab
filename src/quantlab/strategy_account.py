"""P19 long-only SPY/BIL fills on a screened economic panel. No signal generation."""

from decimal import Context, Decimal, localcontext

from quantlab import research_engine
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


def ledger(panel, targets):
    """Map ISO closing fill dates to Decimal SPY weights, investing the remainder in BIL.

    Validate the warm-up too, but enter only on the earliest supplied fill.
    The caller owns signal timing. Existing holdings receive closing gains and
    ex-date actions before trades. Every fill, including entry, costs 5 bp per leg.
    """
    symbols = ("BIL", "SPY")
    if not isinstance(panel, dict) or panel.keys() != set(symbols):
        raise ValueError("Expected a complete SPY/BIL panel")
    if not isinstance(targets, dict) or not targets:
        raise ValueError("Expected closing targets including entry")
    days, inputs = research_engine._inputs(panel, symbols)
    positions = {d.isoformat(): i for i, d in enumerate(days)}
    if not targets.keys() <= positions.keys():
        raise ValueError("Every fill must be an ISO session in the panel")
    start = positions[min(targets)]
    weights, fills = {}, {}
    with localcontext(Context(prec=50)):
        for day, spy in targets.items():
            if not isinstance(spy, Decimal) or not spy.is_finite() or not 0 <= spy <= 1:
                raise ValueError("Expected a finite Decimal SPY weight in [0, 1]")
            weights[day] = {"SPY": spy, "BIL": 1 - spy}
            fills[days[positions[day]]] = ordered_weights(weights[day])[1]
        marks, _ = _account_marks(inputs[start:], symbols, fills[days[start]], Rebalance.BUY_AND_HOLD,
                                  Decimal(10000), Decimal(5), fill_targets=fills)
        entries = [research_engine._entry(mark, Decimal("0.0005"), Decimal(0)) for mark in marks]

    # Feed the audit original dates and named weights independently of the
    # engine's ordered vectors. A wrong fill date or sleeve must fail closed.
    config = dict(starting_cash_usd="10000", fee_bp="5", slippage_bp="0")
    spec = dict(weights=weights[min(targets)], frequency="buy_and_hold")
    research_engine._audit_ledger({s: panel[s][start:] for s in symbols}, config, spec, entries,
                                  fill_weights=weights)
    return entries
