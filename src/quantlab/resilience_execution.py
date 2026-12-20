"""P31.2 execution sensitivity for a fixed sequence of monthly decisions."""

from decimal import Context, Decimal as D, localcontext
from itertools import groupby

from quantlab import history_accounts, research_engine
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


class Engine:
    """Reuse checked P29 prices while retaining a separate raw-terms audit for each account."""

    def __init__(self, panel, *, universe=None):
        self._universe = frozenset(UNIVERSE if universe is None else universe)
        require(isinstance(panel, dict) and panel.keys() == self._universe and self._universe,
                "Expected the P29 universe" if universe is None else "Mismatched explicit universe")
        self._symbols = tuple(sorted(panel))
        self._dates, self._inputs = research_engine._inputs(panel, self._symbols)
        days = history_accounts.sessions()
        require([d.isoformat() for d in self._dates] == days, "Incorrect P31 scoring calendar")
        self._panel = panel
        self._monthly = {day: i for i, day in enumerate(days) if not i or days[i-1][:7] != day[:7]}
        # Independently group the actual sessions to check execution dates against the ledger.
        self._months = [list(rows) for _, rows in groupby(days, key=lambda day: day[:7])]
        require(len(self._monthly) == len(self._months) == 216, "Incomplete P31 execution months")

    def ledger(self, orders, cost_bp, mode, *, selected=None, allow_low_cost=False, selected_lag=0):
        """Preserve the initial close. Later delays earn the extra interval on old holdings."""
        require(type(cost_bp) is int and (cost_bp in (5, 15, 30)
                or (allow_low_cost is True and cost_bp in (0, 1))), "Unexpected execution cost")
        require(mode in ("monthly", "delay", "quarterly"), "Unknown execution schedule")
        require(isinstance(orders, dict) and orders.keys() == self._monthly.keys(), "Expected 216 monthly orders")
        require(type(selected_lag) is int and selected_lag in (0, 1, 5)
                and (not selected_lag or selected is not None), "Expected selected monthly lag")
        if selected is not None:
            require(mode == "monthly" and isinstance(selected, (set, frozenset))
                    and self._months[0][0] in selected and selected <= self._monthly.keys(),
                    "Expected selected monthly fills including entry")
        fills = {}
        for day, i in self._monthly.items():
            weights = orders[day]
            require(isinstance(weights, dict) and weights.keys() == self._universe
                    and all(isinstance(w, D) for w in weights.values()), "Expected Decimal weights for the entire universe")
            target = ordered_weights(weights)[1]
            if selected is not None and day not in selected:
                continue
            if mode == "quarterly" and self._dates[i].month not in (1, 4, 7, 10):
                continue
            execution = i + (1 if mode == "delay" else selected_lag) if i else 0
            fills[self._dates[execution]] = target

        with localcontext(Context(prec=50)):
            marks, _ = _account_marks(self._inputs, self._symbols, fills[self._dates[0]], Rebalance.MONTHLY,
                                      D(10000), D(cost_bp), fill_targets=fills)
            # Allocate the first five basis points to fees, then the remainder to slippage.
            fee_bp = min(cost_bp, 5)
            slip = D(cost_bp - fee_bp) / 10000
            rows = [research_engine._entry(mark, D(fee_bp) / 10000, slip) for mark in marks]
            del marks
        audit = {month[1 if mode == "delay" and j else 0]: orders[month[0]]
                 for j, month in enumerate(self._months) if mode != "quarterly" or j % 3 == 0}
        if selected is not None:
            audit = {month[selected_lag if j else 0]: orders[month[0]]
                     for j, month in enumerate(self._months) if month[0] in selected}
        config = dict(starting_cash_usd="10000", fee_bp=str(fee_bp), slippage_bp=str(cost_bp - fee_bp))
        spec = dict(weights=orders[self._months[0][0]], frequency="monthly")
        research_engine._audit_ledger(self._panel, config, spec, rows, fill_weights=audit)
        return rows
