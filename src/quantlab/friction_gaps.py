"""P40.2 compare quarterly and monthly accounts at identical trading costs."""

from decimal import Context, Decimal, InvalidOperation, localcontext

from quantlab.general_gaps import FULL, WINDOWS, _periods
from quantlab.historian import require

NAMES = ("mix", "bills", "fixed")
FEES = ("5", "15", "30")
CASES = {mode + fee for mode in ("monthly", "quarterly") for fee in FEES}


def _cost(account):
    value = account.get("cost_usd")
    require(isinstance(value, str), "Expected dollar trading costs")
    try:
        cost = Decimal(value)
    except InvalidOperation:
        raise ValueError("Invalid trading costs") from None
    require(cost.is_finite() and cost >= 0, "Invalid trading costs")
    return cost


def _compare(monthly, quarterly):
    m, q = _periods(monthly), _periods(quarterly)
    return dict(
        growth=str(q[FULL]["cagr"] - m[FULL]["cagr"]),
        relief=str(m[FULL]["max_drawdown"] - q[FULL]["max_drawdown"]),
        turnover_saved=str(m[FULL]["turnover"] - q[FULL]["turnover"]),
        cost_saved=str(_cost(monthly) - _cost(quarterly)),
        growth_wins=sum(q[w]["cagr"] > m[w]["cagr"] for w in WINDOWS),
        loss_wins=sum(q[w]["max_drawdown"] < m[w]["max_drawdown"] for w in WINDOWS),
    )


def evaluate(accounts):
    """Positive differences favor quarterly resets. Ties earn no window wins."""
    require(isinstance(accounts, dict) and accounts.keys() == set(NAMES), "Expected three P40 portfolios")
    result = {}
    with localcontext(Context(prec=100)):
        for name in NAMES:
            cases = accounts[name]
            require(isinstance(cases, dict) and cases.keys() == CASES, "Expected six P40 cases")
            result[name] = {fee: _compare(cases["monthly"+fee], cases["quarterly"+fee]) for fee in FEES}
    return result
