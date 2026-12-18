"""P27.2 continuous monthly multi-asset accounts and matched SPY/BIL controls."""

from datetime import date
from decimal import Context, Decimal as D, localcontext

from quantlab import research_engine, strategy_walk
from quantlab.historian import require
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights

_METHODS = ("equal", "inverse", "parity")


def _orders(symbols, sessions, decisions):
    """Validate all targets and fills before pricing any method."""
    slots = [(sessions[i - 1], day) for i, day in enumerate(sessions)
             if day >= "2020-01-01" and sessions[i - 1][:7] != day[:7]]
    require(isinstance(decisions, list) and len(decisions) == len(slots) == 72,
            "Expected all 72 monthly decisions")
    risky = [s for s in symbols if s != "BIL"]
    share = (D(".8") / len(risky)).quantize(D("1e-14"))
    equal = dict.fromkeys(risky, share)
    equal[risky[0]] += D(".8") - sum(equal.values())
    equal["BIL"] = D(".2")
    orders = {k: {} for k in _METHODS}
    for (signal, fill), decision in zip(slots, decisions, strict=True):
        require(isinstance(decision, dict) and decision.get("signal_date") == signal
                and decision.get("fill_date") == fill, "Expected previous-close signals and first-session fills")
        targets = decision.get("weights")
        require(isinstance(targets, dict) and targets.keys() == set(_METHODS), "Missing or extra allocation method")
        for key, schedule in orders.items():
            target = targets[key]
            require(isinstance(target, dict) and target.keys() == set(symbols), "Incomplete allocation universe")
            weights = {s: research_engine._amount(target[s], computed=True) for s in symbols}
            require(weights["BIL"] == D(".2") and all(weights[s] > 0 for s in risky),
                    "Expected positive allocations and exactly 20% in BIL")
            ordered_weights(weights)
            require(key != "equal" or weights == equal, "Incorrect equal-weight allocation")
            schedule[fill] = weights
    return orders


def evaluate(panel, decisions, slip):
    """Enter each mandate at the January 2020 close, then carry holdings through 2025."""
    require(isinstance(panel, dict) and {"SPY", "BIL"} < panel.keys()
            and all(isinstance(s, str) for s in panel), "Expected SPY, BIL and additional ETFs")
    require(slip in ("0", "10"), "Expected extra slippage of 0 or 10 bp")
    symbols = tuple(sorted(panel))
    sessions = strategy_walk.sessions()
    with localcontext(Context(prec=50)):
        orders = _orders(symbols, sessions, decisions)
        days, inputs = research_engine._inputs(panel, symbols)
        require([day.isoformat() for day in days] == sessions, "Unexpected P27 session calendar")
        start = sessions.index(min(orders["equal"]))
        active = {s: panel[s][start:] for s in symbols}
        control = dict.fromkeys(symbols, D(0))
        control.update(SPY=D(".8"), BIL=D(".2"))
        config = dict(starting_cash_usd="10000", fee_bp="5", slippage_bp=slip)
        fee, extra = D(5), D(slip)
        ledgers = {}
        for key in (*_METHODS, "benchmark", "passive"):
            schedule = orders.get(key)
            initial = schedule[sessions[start]] if schedule else control
            fills = {date.fromisoformat(d): ordered_weights(w)[1] for d, w in schedule.items()} if schedule else None
            frequency = Rebalance.MONTHLY if key == "benchmark" else Rebalance.BUY_AND_HOLD
            marks, _ = _account_marks(inputs[start:], symbols, ordered_weights(initial)[1], frequency,
                                      D(10000), fee + extra, fill_targets=fills)
            rows = [research_engine._entry(m, fee / 10000, extra / 10000) for m in marks]
            # The independent audit uses raw terms and named mandates. Both controls
            # keep zero-weight sleeves so they share the same calendar and inputs.
            spec = dict(weights=initial, frequency=frequency.value)
            research_engine._audit_ledger(active, config, spec, rows, fill_weights=schedule)
            ledgers[key] = rows
        return ledgers
