"""P49.3 Attribute the revised schedule's relative wealth to returns and charges."""

from decimal import Context, Decimal as D, localcontext
from itertools import groupby

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def _step(day, row, prior):
    require(isinstance(row, dict) and row.get("date") == day, "Incorrect P49 session")
    before = _ledger_number(row, "wealth_before_costs_usd")
    after = _ledger_number(row, "wealth_usd")
    charge = _ledger_number(row, "cost_usd")
    gross = 1 + _ledger_number(row, "gross_return")
    net = 1 + _ledger_number(row, "net_return")
    require(min(before, after, gross, net) > 0 and charge < before, "Invalid P49 balance")
    _same(gross * prior, before, "P49 gross balance")
    _same(before - charge, after, "P49 charge")
    _same(net * prior, after, "P49 net balance")
    return after, net, gross, 1 - charge / before


def compare(revised_rows, reverted_rows):
    """Return cumulative log differences in bp, revised minus reverted.

    A positive cost contribution means the revised schedule lost less to charges.
    Each monthly total includes the first session's return from the prior close.
    """
    days = history_accounts.sessions()
    require(all(isinstance(rows, list) and len(rows) == len(days)
                for rows in (revised_rows, reverted_rows)), "Expected complete P49 ledgers")
    with localcontext(Context(prec=90)):
        a = b = D(10000)
        gross = cost = D(0)
        monthly = {}
        pairs = zip(days, revised_rows, reverted_rows, strict=True)
        for month, group in groupby(pairs, key=lambda item: item[0][:7]):
            start = a / b
            net_factor = gross_factor = fee_factor = D(1)
            for day, left, right in group:
                a, n1, g1, f1 = _step(day, left, a)
                b, n2, g2, f2 = _step(day, right, b)
                net_factor *= n1 / n2
                gross_factor *= g1 / g2
                fee_factor *= f1 / f2
            if month < "2011":
                continue
            if not monthly:
                opening = start
            net = net_factor.ln()
            _same(net, (a / b / start).ln(), "P49 monthly relative wealth")
            _same(net, gross_factor.ln() + fee_factor.ln(), "P49 monthly components")
            monthly[month] = net
            gross += gross_factor.ln()
            cost += fee_factor.ln()
        require(len(monthly) == 180, "Incomplete P49 months")
        total = sum(monthly.values())
        _same(total, (a / b / opening).ln(), "P49 relative wealth")
        _same(total, gross + cost, "P49 log components")

        # Use the first chronological month for numerical ties at ledger precision.
        def extreme(select):
            value = select(monthly.values())
            return next(k for k, v in monthly.items() if abs(v - value) <= D("1e-40"))

        return dict(net_log_bp=str(total * 10000), gross_log_bp=str(gross * 10000),
                    cost_log_bp=str(cost * 10000), best_month=extreme(max), worst_month=extreme(min),
                    monthly={k: str(v * 10000) for k, v in monthly.items()})
