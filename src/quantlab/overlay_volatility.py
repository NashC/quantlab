"""Monthly exposure cap using 63 completed daily excess returns."""

from decimal import Context, Decimal as D, ROUND_DOWN, localcontext
from quantlab import dynamic_walk
from quantlab.historian import require
from quantlab.portfolio import ordered_weights


def cap(weights, changes):
    ordered_weights(weights)
    require(weights["BIL"] >= D(".2") and len(changes) == 63
            and all(isinstance(x,D) and x.is_finite() for x in changes), "Invalid volatility inputs")
    with localcontext(Context(prec=50)):
        mean = sum(changes)/63
        risk = (sum((x-mean)**2 for x in changes)*252/62).sqrt()
        if risk <= D(".10"):
            return weights.copy()
        factor = D(".10")/risk
        target = {k:(w*factor).quantize(D("1e-24"),rounding=ROUND_DOWN)
                  for k,w in weights.items() if k != "BIL"}
        target["BIL"] = 1-sum(target.values())
        ordered_weights(target)
        return target


def build(panel, orders):
    days = dynamic_walk.sessions()
    require(set(orders) == {s["fill_date"] for s in dynamic_walk.schedule(days)}
            and all([r["date"] for r in rows] == days for rows in panel.values()), "Wrong risk calendar")
    levels = {k:[D(r["total_index"]) for r in rows] for k,rows in panel.items()}
    require(all(all(x.is_finite() and x>0 for x in v) for v in levels.values()), "Invalid index")
    result = {}
    with localcontext(Context(prec=50)):
        for i, day in enumerate(days):
            if day not in orders:
                continue
            w = orders[day]
            require(w.keys() == levels.keys() and i >= 64, "Incomplete risk history")
            changes = [sum(w[k]*(v[j]/v[j-1]-1) for k,v in levels.items())
                       - (levels["BIL"][j]/levels["BIL"][j-1]-1) for j in range(i-63,i)]
            result[day] = cap(w,changes)
    return result
