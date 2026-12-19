"""P37.2 conditional growth gaps using the equal-weight control's prior trend."""

from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def _balances(rows, days):
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete P37 ledger")
    values = [D(10000)]
    for row, day in zip(rows, days, strict=True):
        require(isinstance(row, dict) and row.get("date") == day, "Incorrect P37 session")
        value = _ledger_number(row, "wealth_usd")
        factor = 1 + _ledger_number(row, "net_return")
        require(value > 0 and factor > 0, "Invalid P37 balance or return")
        _same(value, values[-1] * factor, "P37 net balance")
        values.append(value)
    return values


def evaluate(rows, control):
    """Return 252 times the mean daily log growth difference per prior regime."""
    days = history_accounts.sessions()
    with localcontext(Context(prec=80)):
        strategy = _balances(rows, days)
        base = _balances(control, days)
        counts = dict(up=0, down=0)
        linked = dict(up=D(1), down=D(1))
        for i, day in enumerate(days):
            if day < "2011":
                continue
            # Index zero is opening cash. Index i is the close before session i.
            regime = "up" if base[i] >= base[i-126] else "down"
            linked[regime] *= (strategy[i+1] * base[i]) / (strategy[i] * base[i+1])
            counts[regime] += 1

        start = len(days) - sum(counts.values())
        _same(linked["up"] * linked["down"],
              strategy[-1] * base[start] / (strategy[start] * base[-1]), "P37 linked regimes")
        return {k: dict(sessions=n, growth_gap=str(252 * linked[k].ln() / n) if n else None)
                for k, n in counts.items()}
