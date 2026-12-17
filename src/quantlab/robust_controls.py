"""P20.1 monthly SPY/BIL controls for an audited P19 ledger."""

from decimal import Context, Decimal as D, localcontext

from quantlab import research_engine
from quantlab.historian import require


def _target(value):
    # Use a fixed number of fractional digits so 1 - value and the sum of
    # both sleeves are exactly representable in the 50-digit account.
    return value.quantize(D("1e-40"))


def _match(relative, mean):
    """Solve for a monthly reset weight, accounting for drift between fills.

    For relative SPY/BIL growth r since a fill, the held SPY weight is
    w*r / (w*r + 1-w). This is strictly increasing for positive r. Post-fee
    targets scale both sleeves equally, so no portfolio simulation is needed
    inside the bisection.
    """
    if mean in (0, 1):
        return mean
    low, high = D(0), D(1)
    for _ in range(80):
        weight = _target((low + high) / 2)
        bills = 1 - weight
        stocks = (weight * r for r in relative)
        achieved = sum(s / (s + bills) for s in stocks) / len(relative)
        if abs(achieved - mean) <= D("1e-14"):
            return weight
        if achieved < mean:
            low = weight
        else:
            high = weight
    raise ValueError("Monthly control could not match mean SPY exposure")


def controls(panel, ledger):
    """Return monthly fill dates mapped to long-only Decimal SPY targets.

    'matched' uses the full sample and both funds' realized returns. It is a
    retrospective attribution diagnostic only, ineligible for ranking or live
    decisions. 'lagged' starts at 80% and resets each month to the previous
    calendar year's average strategy exposure. As in P19, an interval belongs
    to the year it ends and earns the allocation from the preceding close.
    No weight at the final close enters either average.
    """
    require(set(panel) == {"SPY", "BIL"} and len(ledger) >= 2, "Expected SPY/BIL and held intervals")
    days = [row["date"] for row in ledger]
    for series in panel.values():
        research_engine.validate_rows(series)
        require([r["date"] for r in series if r["date"] >= "2017-01-01"] == days,
                "Control ledger must cover the complete scored panel")
    require(days[0] == "2017-01-03", "Expected the first P19 closing fill")
    scored = {s: rows[-len(days):] for s, rows in panel.items()}
    with localcontext(Context(prec=50)):
        holdings, relative, lagged = [], [], {}
        by_year = {}
        for i, (day, row) in enumerate(zip(days, ledger, strict=True)):
            prices = {}
            for name in panel:
                level = scored[name][i]["total_index"]
                require(row["sleeves"][name]["total_index"] == level, "Control price path mismatch")
                prices[name] = D(level)
            if i:
                by_year.setdefault(int(day[:4]), []).append(holdings[-1])
            if not i or days[i - 1][:7] != day[:7]:
                anchor = prices
                previous = by_year.get(int(day[:4]) - 1)
                lagged[day] = _target(sum(previous) / len(previous)) if previous else D("0.8")
            if i < len(days) - 1:
                relative.append((prices["SPY"] / anchor["SPY"]) / (prices["BIL"] / anchor["BIL"]))
            spy = research_engine._ledger_number(row["sleeves"]["SPY"], "weight")
            bil = research_engine._ledger_number(row["sleeves"]["BIL"], "weight")
            require(abs(spy + bil - 1) <= D("1e-45"), "Control input weights must sum to one")
            holdings.append(spy)
        weight = _match(relative, sum(holdings[:-1]) / len(relative))
        return {"matched": dict.fromkeys(lagged, weight), "lagged": lagged}
