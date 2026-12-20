"""P36.2 equal, single-horizon and blended orders for nine funds plus BIL."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction

from quantlab import dynamic_walk
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount

HORIZONS = (105, 126, 147)
SCALE = 10**24


def _allocate(votes):
    """Divide 80% by vote count, breaking equal remainders by ticker."""
    count = sum(votes.values())
    sleeve = 4 * SCALE // 5
    units, remainder = {}, {}
    for ticker, value in votes.items():
        units[ticker], remainder[ticker] = divmod(sleeve * value, count)
    for ticker in sorted(votes, key=lambda k: (-remainder[k], k))[:sleeve - sum(units.values())]:
        units[ticker] += 1
    weights = {k: D(v) / SCALE for k, v in units.items()}
    weights["BIL"] = D(".2")
    ordered_weights(weights)
    return weights


def build(panel, *, risky_count=9):
    """Form monthly targets from index levels available through the preceding close."""
    require(type(risky_count) is int and risky_count in (8, 9), "Unexpected fund count")
    require(isinstance(panel, dict) and len(panel) == risky_count + 1 and "BIL" in panel
            and all(isinstance(k, str) and k and k.strip() == k for k in panel),
            f"Expected {risky_count} symbols and BIL")
    days = dynamic_walk.sessions()
    positions = {d:i for i,d in enumerate(days)}
    levels = {}
    for ticker, rows in panel.items():
        require(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(r, dict) and r.get("date") == day for r,day in zip(rows, days)),
                "Invalid signal calendar")
        levels[ticker] = [_amount(row.get("total_index"), computed=True) for row in rows]
        require(min(levels[ticker]) > 0, "Nonpositive signal level")
    symbols = sorted(panel.keys() - {"BIL"})
    orders = {f"relative_{n}": {} for n in HORIZONS}
    orders.update(blend={}, equal={})
    with localcontext(Context(prec=50)):
        control = _allocate(dict.fromkeys(symbols, 1))
        for slot in dynamic_walk.schedule(days):
            day = slot["fill_date"]
            end = positions[day] - 1
            require(end >= max(HORIZONS) and days[end] == slot["signal_date"], "Missing momentum history")
            votes = dict.fromkeys(symbols, 0)
            for n in HORIZONS:
                scores = {k: round((Fraction(levels[k][end]) / Fraction(levels[k][end-n]) - 1) * 10**12)
                          for k in symbols}
                picks = sorted(symbols, key=lambda k: (-scores[k], k))[:4]
                orders[f"relative_{n}"][day] = _allocate({k:int(k in picks) for k in symbols})
                for ticker in picks:
                    votes[ticker] += 1
            orders["blend"][day] = _allocate(votes)
            orders["equal"][day] = control.copy()
    _audit(levels, days, orders)
    return orders


def _audit(levels, days, orders):
    """Independently compare endpoint growth and each target using Decimal."""
    with localcontext(Context(prec=90)):
        for i, day in enumerate(days):
            if day < "2008" or days[i-1][:7] == day[:7]:
                continue
            votes = {}
            for n in HORIZONS:
                growth = {k:round(values[i-1]/values[i-1-n]-1,12)
                          for k,values in levels.items() if k != "BIL"}
                picks = sorted(growth,key=lambda k:(-growth[k],k))[:4]
                votes[n] = set(picks)
            for name,schedule in orders.items():
                for symbol in levels:
                    if symbol == "BIL":
                        expected = D(".2")
                    elif name == "equal":
                        expected = D(".8")/(len(levels)-1)
                    elif name == "blend":
                        expected = D(".2")*sum(symbol in v for v in votes.values())/3
                    else:
                        expected = D(".2") if symbol in votes[int(name.split("_")[1])] else D(0)
                    require(abs(schedule[day][symbol]-expected) < D("1e-24"), "Changed P36 allocation")
