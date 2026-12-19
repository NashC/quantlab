"""P32.3 count actual underwater closes, including unfinished loss episodes."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from itertools import groupby

from quantlab import diagnostics, history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def evaluate(rows, days):
    """Include initial cash and exclude recovery closes. First episode wins ties."""
    require(days == history_accounts.sessions() and isinstance(rows, list) and len(rows) == len(days),
            "Expected complete P32 ledger and calendar")
    with localcontext(Context(prec=50)):
        values, losses = [D(10000)], [D(0)]
        high = values[0]
        for day, row in zip(days, rows, strict=True):
            require(isinstance(row, dict) and row.get("date") == day, "Mismatched recovery date")
            value = _ledger_number(row, "wealth_usd")
            require(value > 0, "Nonpositive recovery balance")
            _same(value, values[-1] * (1 + _ledger_number(row, "net_return")), "recovery balance")
            values.append(value)
            high = max(high, value)
            loss = 1 - value / high
            _same(_ledger_number(row, "drawdown"), loss, "recovery drawdown")
            losses.append(loss)

        labels = ["initial_cash", *days]
        episodes = []
        for underwater, indices in groupby(range(len(losses)), key=lambda i: losses[i] > 0):
            if not underwater:
                continue
            run = list(indices)
            trough = max(run, key=losses.__getitem__)
            end = run[-1] + 1
            episodes.append(dict(peak=labels[run[0]-1], trough=labels[trough],
                                 recovery=labels[end] if end < len(labels) else None,
                                 max_drawdown=str(losses[trough]), underwater_sessions=len(run)))

        empty = dict(peak=None, trough=None, recovery=None, max_drawdown="0", underwater_sessions=0)
        deepest = max(episodes, key=lambda e: D(e["max_drawdown"]), default=empty)
        longest = max(episodes, key=lambda e: e["underwater_sessions"], default=empty)
        dates = ["initial_cash", *map(date.fromisoformat, days)]
        expected = diagnostics.drawdown_detail(dates, values)
        require(bool(episodes) == bool(expected), "Inconsistent drawdown presence")
        if expected:
            require(all(deepest[k] == (str(expected[k]) if expected[k] else None)
                        for k in ("peak", "trough", "recovery"))
                    and D(deepest["max_drawdown"]) == expected["loss"], "Inconsistent deepest episode")
        open_count = episodes[-1]["underwater_sessions"] if episodes and not episodes[-1]["recovery"] else 0
        return dict(deepest=deepest, longest=longest, underwater_sessions=sum(v > 0 for v in losses),
                    open_sessions=open_count)
