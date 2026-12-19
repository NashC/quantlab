"""P41.3 locate quarterly performance differences in time, without causal claims."""

from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def evaluate(monthly, quarterly):
    """Sum quarterly minus monthly log returns by calendar month in the quarter.

    The first close includes the prior holdings' return and any reset cost at
    that close. Later differences can reflect earlier trades, so these sums
    cannot isolate the effect of skipping a particular rebalance.
    """
    days = history_accounts.sessions()
    require(all(isinstance(rows, list) and len(rows) == len(days) for rows in (monthly, quarterly)),
            "Expected complete P41 ledgers")
    with localcontext(Context(prec=80)):
        previous = [D(10000), D(10000)]
        gaps = {}
        for day, m, q in zip(days, monthly, quarterly, strict=True):
            month = day[:7]
            if day >= "2011" and not gaps:
                opening = previous.copy()
            factors = []
            for index, row in enumerate((m, q)):
                require(isinstance(row, dict) and row.get("date") == day, "Incorrect P41 session")
                balance = _ledger_number(row, "wealth_usd")
                factor = 1 + _ledger_number(row, "net_return")
                require(balance > 0 and factor > 0, "Invalid P41 balance or return")
                _same(balance, previous[index] * factor, "P41 net balance")
                previous[index] = balance
                factors.append(factor)
            if day >= "2011":
                gap = (factors[1] / factors[0]).ln()
                gaps[month] = gaps.get(month, D(0)) + gap

        require(len(gaps) == 180, "Expected 180 P41 months")
        parts = [D(0)] * 3
        for month, gap in gaps.items():
            parts[(int(month[-2:]) - 1) % 3] += gap
        total = sum(parts)
        relative = (previous[1] / opening[1]) / (previous[0] / opening[0])
        _same(total, relative.ln(), "P41 relative wealth")

        def extreme(select):
            month = select(gaps, key=gaps.get)  # first chronological month wins ties
            return dict(month=month, gap=str(gaps[month]))

        return dict(total=str(total), first=str(parts[0]), second=str(parts[1]),
                    third=str(parts[2]), best=extreme(max), worst=extreme(min))
