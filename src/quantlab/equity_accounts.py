"""P28.3 execution and reconciliation of constant equity mandates from January 2020."""

from decimal import Context, Decimal as D, localcontext

from quantlab import equity_mix, research_engine, strategy_walk
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


def evaluate(panel, targets, slip):
    """Carry each account through the last 2025 close without a terminal sale."""
    require(isinstance(panel, dict) and panel.keys() == UNIVERSE.keys(), "Expected the full P27 ETF universe")
    require(slip in ("0", "10"), "Expected extra slippage of 0 or 10 bp")
    sessions = strategy_walk.sessions()
    symbols = tuple(sorted(panel))
    with localcontext(Context(prec=50)):
        equity_mix.verify(targets)
        days, inputs = research_engine._inputs(panel, symbols)
        require([day.isoformat() for day in days] == sessions, "Unexpected P28 session calendar")
        start = sessions.index("2020-01-02")
        active = {s: panel[s][start:] for s in symbols}
        config = dict(starting_cash_usd="10000", fee_bp="5", slippage_bp=slip)
        fee, extra = D(5), D(slip)
        ledgers = {}
        for key, target in targets.items():
            weights = {s: research_engine._amount(target[s]) for s in symbols}
            frequency = Rebalance.BUY_AND_HOLD if key == "passive" else Rebalance.MONTHLY
            marks, _ = _account_marks(inputs[start:], symbols, ordered_weights(weights)[1],
                                      frequency, D(10000), fee + extra)
            rows = [research_engine._entry(mark, fee / 10000, extra / 10000) for mark in marks]
            # Rebuild pretrade balances from raw prices, splits and distributions.
            # Check dated fills, all trades, gross-to-net funding and post-cost targets.
            spec = dict(weights=weights, frequency=frequency.value)
            research_engine._audit_ledger(active, config, spec, rows)
            ledgers[key] = rows
        return ledgers
