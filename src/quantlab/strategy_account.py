"""P19 long-only SPY/BIL fills on a screened economic panel. No signal generation."""

from decimal import Context, Decimal, localcontext

from quantlab import research_engine
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


def ledger(panel, targets, *, fee_bp="5", slippage_bp="0"):
    """Map ISO closing fill dates to Decimal SPY weights, investing the remainder in BIL.

    Validate the warm-up too, but enter only on the earliest supplied fill.
    The caller owns signal timing. Existing holdings receive closing gains and
    ex-date actions before trades. Apply the combined fee and
    slippage rate to each traded dollar, including entry. Preserve the P19
    default of a 5 bp fee with no additional slippage.
    """
    symbols = ("BIL", "SPY")
    if not isinstance(panel, dict) or panel.keys() != set(symbols):
        raise ValueError("Expected a complete SPY/BIL panel")
    if not isinstance(targets, dict) or not targets:
        raise ValueError("Expected closing targets including entry")
    fee, slippage = (research_engine._amount(v) for v in (fee_bp, slippage_bp))
    with localcontext(Context(prec=50)):
        combined = fee + slippage
        if combined >= 10000:
            raise ValueError("Expected combined costs below 10,000 bp")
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
                                  Decimal(10000), combined, fill_targets=fills)
        fee_rate, slippage_rate = fee / 10000, slippage / 10000
        entries = [research_engine._entry(mark, fee_rate, slippage_rate) for mark in marks]

    # Feed the audit original dates and named weights independently of the
    # engine's ordered vectors. A wrong fill date or sleeve must fail closed.
    config = dict(starting_cash_usd="10000", fee_bp=fee_bp, slippage_bp=slippage_bp)
    spec = dict(weights=weights[min(targets)], frequency="buy_and_hold")
    research_engine._audit_ledger({s: panel[s][start:] for s in symbols}, config, spec, entries,
                                  fill_weights=weights)
    return entries
