"""P42.3 condition monthly comparisons on prior long Treasury performance."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction

from quantlab import history_accounts
from quantlab.explore_matched import GROUPS
from quantlab.historian import require
from quantlab.research_engine import _amount, _ledger_number
from quantlab.strategy_audit import _same


def evaluate(panel, monthly, selective):
    """TLT versus BIL is a duration proxy. It does not measure yield changes.

    Each label is frozen at the preceding close for the entire next month.
    Ties enter the lagging bucket. Only strict net return gains count as wins.
    """
    days = history_accounts.sessions()
    require(isinstance(panel, dict) and set(panel) == {*GROUPS["bonds"].split(), "BIL"},
            "Expected full P42 bond panel")
    for rows in (*panel.values(), monthly, selective):
        require(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(row, dict) and row.get("date") == day
                        for row, day in zip(rows, days)), "Changed P42 calendar")
    levels = {}
    for name in ("TLT", "BIL"):
        levels[name] = [_amount(row.get("total_index"), computed=True) for row in panel[name]]
        require(min(levels[name]) > 0, "Nonpositive P42 index")
    tlt, bil = levels["TLT"], levels["BIL"]
    results = {key: dict(months=0, wins=0, gap=D(0)) for key in ("leading", "lagging")}
    with localcontext(Context(prec=80)):
        balances = [D(10000), D(10000)]
        for i, day in enumerate(days):
            if day >= "2011" and day[:7] != days[i-1][:7]:
                if day[:4] == "2011" and day[5:7] == "01":
                    opening = balances.copy()
                start = balances.copy()
                end = i - 1
                leading = (Fraction(tlt[end]) / Fraction(tlt[end-63])
                           > Fraction(bil[end]) / Fraction(bil[end-63]))
                bucket = results["leading" if leading else "lagging"]
            for j, row in enumerate((monthly[i], selective[i])):
                wealth = _ledger_number(row, "wealth_usd")
                factor = 1 + _ledger_number(row, "net_return")
                require(wealth > 0 and factor > 0, "Invalid P42 wealth or return")
                _same(wealth, balances[j] * factor, "P42 net wealth")
                balances[j] = wealth
            if day >= "2011" and (i+1 == len(days) or days[i+1][:7] != day[:7]):
                relative = (Fraction(balances[1]) * Fraction(start[0])
                            / (Fraction(balances[0]) * Fraction(start[1])))
                bucket["months"] += 1
                bucket["wins"] += int(relative > 1)
                bucket["gap"] += (D(relative.numerator) / D(relative.denominator)).ln()

        require(sum(r["months"] for r in results.values()) == 180, "Incomplete P42 months")
        combined = (balances[1] / opening[1]) / (balances[0] / opening[0])
        _same(sum(r["gap"] for r in results.values()), combined.ln(), "P42 regime reconciliation")
        return {k: dict(r, gap=str(r["gap"])) for k, r in results.items()}
