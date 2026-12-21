"""P53.3 Independent fixed allocations and realized risk from closing marks."""
from decimal import Context, Decimal as D, InvalidOperation, localcontext

from quantlab import history_accounts, lag_execution
from quantlab.general_gaps import FULL, WINDOWS
from quantlab.historian import require
from quantlab.research_engine import _amount, _ledger_number


def verify_grid(panel, grid):
    """Check the full schedule in whole 1e-24 units including ticker tie breaks."""
    require(isinstance(panel, dict) and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL),
            "Invalid P53 basket")
    require(isinstance(grid, dict) and grid.keys() == {"20", "30", "40", "50", "60"},
            "Incomplete fixed grid")
    dates = {}
    for day in history_accounts.sessions():
        dates.setdefault(day[:7], day)
    fills = set(dates.values())
    symbols = sorted(panel.keys() - {"BIL"})
    for key, orders in grid.items():
        require(isinstance(orders, dict) and orders.keys() == fills, "Incorrect fixed calendar")
        units = int(key) * 10**22
        part, extra = divmod(10**24 - units, len(symbols))
        expected = {k: part + (rank < extra) for rank, k in enumerate(symbols)}
        expected["BIL"] = units
        for target in orders.values():
            require(isinstance(target, dict) and target.keys() == panel.keys(), "Incorrect fixed basket")
            for name, value in target.items():
                require(isinstance(value, D) and value.is_finite() and 0 < value < 1,
                        "Invalid fixed weight")
                num, den = value.as_integer_ratio()
                require(num * 10**24 == expected[name] * den, "Incorrect fixed weight")


def verify_risk(panel, rows, risk):
    """Compare portfolio and bill gross returns, including each window's first close."""
    days = history_accounts.sessions()
    require(isinstance(panel, dict) and isinstance(panel.get("BIL"), list)
            and isinstance(rows, list) and len(panel["BIL"]) == len(rows) == len(days),
            "Incomplete P53 history")
    require(isinstance(risk, dict) and risk.keys() == {FULL, *WINDOWS}, "Missing P53 periods")
    with localcontext(Context(prec=90)):
        squared = []
        for day, row, bill in zip(days, rows, panel["BIL"], strict=True):
            require(isinstance(row, dict) and isinstance(bill, dict)
                    and row.get("date") == bill.get("date") == day, "Incorrect risk calendar")
            wealth = _ledger_number(row, "wealth_usd")
            index = _amount(bill.get("total_index"), computed=True)
            require(wealth > 0 and index > 0, "Invalid closing marks")
            if day >= "2011":
                loss = max(D(0), index / last_index - wealth / last_wealth)
                squared.append((day[:4], loss * loss))
            last_wealth, last_index = wealth, index
        for period, value in risk.items():
            require(isinstance(value, str) and 0 < len(value) <= 150, "Missing realized risk")
            try:
                observed = D(value)
            except InvalidOperation:
                raise ValueError("Invalid realized risk") from None
            sample = [x for year, x in squared if period[:4] <= year <= period[-4:]]
            expected = (252 * sum(sample) / len(sample)).sqrt()
            require(observed.is_finite() and observed >= 0 and abs(observed - expected) <= D("1e-35"),
                    f"Independent downside mismatch in {period}")
