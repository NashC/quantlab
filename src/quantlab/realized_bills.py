"""P53.2 Realized annualized downside of daily net returns relative to BIL."""
from bisect import bisect_left
from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.general_gaps import FULL, WINDOWS
from quantlab.historian import require
from quantlab.research_engine import _amount, _ledger_number


def measure(panel, rows):
    """Include every scored session, including the first return in each window."""
    days = history_accounts.sessions()
    bills = panel.get("BIL") if isinstance(panel, dict) else None
    require(isinstance(rows, list) and isinstance(bills, list)
            and len(rows) == len(bills) == len(days), "Incomplete P53 history")
    with localcontext(Context(prec=80)):
        squares = []
        for i, (day, row, bill) in enumerate(zip(days, rows, bills, strict=True)):
            require(isinstance(row, dict) and isinstance(bill, dict)
                    and day == row.get("date") == bill.get("date"), "Incorrect P53 session")
            if not i:
                require("total_return" in bill and bill["total_return"] is None,
                        "Unexpected opening bill return")
                squares.append(D(0))
                continue
            net = _ledger_number(row, "net_return")
            benchmark = _amount(bill.get("total_return"), computed=True)
            require(net > -1 and benchmark > -1, "Invalid P53 return")
            squares.append(min(D(0), net - benchmark) ** 2)

        result = {}
        for label in (FULL, *WINDOWS):
            start, end = label.split("–")
            first = bisect_left(days, start)
            stop = bisect_left(days, str(int(end) + 1))
            result[label] = str((252 * sum(squares[first:stop]) / (stop - first)).sqrt())
        return result
