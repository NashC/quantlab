"""P36.4 compare each rule with the equal-weight account in its own universe."""

from decimal import Context, Decimal, InvalidOperation, localcontext
import re

from quantlab.historian import require

RULES = ("adaptive", "blend", "relative_105", "relative_126", "relative_147")
FULL = "2011–2025"
WINDOWS = tuple(f"{y}–{y+2}" for y in range(2011, 2026, 3))
METRICS = ("cagr", "max_drawdown", "total_return", "turnover")


def _periods(account):
    require(isinstance(account, dict) and isinstance(account.get("ledger_sha256"), str)
            and re.fullmatch("[0-9a-f]{64}", account["ledger_sha256"]), "Invalid P36 ledger digest")
    periods = account.get("periods")
    require(isinstance(periods, dict) and periods.keys() == {FULL, *WINDOWS}, "Incomplete P36 periods")
    result = {}
    for label, row in periods.items():
        require(isinstance(row, dict) and all(isinstance(row.get(k), str) for k in METRICS),
                "Missing P36 metrics")
        try:
            values = {k: Decimal(row[k]) for k in METRICS}
        except InvalidOperation:
            raise ValueError("Invalid P36 number") from None
        require(all(v.is_finite() for v in values.values()) and values["cagr"] > -1
                and values["total_return"] > -1 and values["turnover"] >= 0
                and 0 <= values["max_drawdown"] <= 1, "Invalid P36 metrics")
        result[label] = values
    return result


def evaluate(accounts):
    """Return signed fractional gaps and strict win counts over five disjoint windows."""
    require(isinstance(accounts, dict) and accounts.keys() == {"equal", *RULES}, "Expected six P36 accounts")
    with localcontext(Context(prec=96)):
        control = _periods(accounts["equal"])
        result = {}
        for name in RULES:
            rule = _periods(accounts[name])
            result[name] = dict(
                growth_gap=str(rule[FULL]["cagr"] - control[FULL]["cagr"]),
                loss_relief=str(control[FULL]["max_drawdown"] - rule[FULL]["max_drawdown"]),
                growth_wins=sum(rule[w]["cagr"] > control[w]["cagr"] for w in WINDOWS),
                loss_wins=sum(rule[w]["max_drawdown"] < control[w]["max_drawdown"] for w in WINDOWS),
            )
        return result
