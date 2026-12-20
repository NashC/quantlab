"""P44.3 common-cost growth crossovers inside sign-changing P43 grid intervals."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from functools import lru_cache

from quantlab import history_accounts
from quantlab.bond_omit import FUNDS
from quantlab.explore_fees import FEES, NAMES
from quantlab.general_gaps import FULL
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.strategy_audit import _same


def _net(held, weights, rate):
    """Solve capital + rate * sum(abs(capital * target - held)) = gross.

    Each purchase set gives an affine equation. Starting at gross, a lower
    solution can turn purchases into sales. Confirm the original equation
    after every solve, including ties at a change of direction.
    """
    gross = trial = sum(held)
    for _ in range(len(held) + 2):
        old = target = D(0)
        for amount, weight in zip(held, weights, strict=True):
            if trial * weight >= amount:
                old += amount
                target += weight
            else:
                old -= amount
                target -= weight
        trial = (gross + rate * old) / (1 + rate * target)
        traded = sum(abs(trial*w - h) for h,w in zip(held, weights, strict=True))
        if abs(trial + rate*traded - gross) <= gross * D("1e-50"):
            return trial
    raise ValueError("Unresolved self-financing trade")


def _curve(indices, levels, opening, schedule):
    orders, selected = schedule
    require(selected and min(selected) == min(indices) and selected <= orders.keys(),
            "Incomplete crossover schedule")
    # A full reset leaves exact target proportions after costs. The common
    # scale at the last warmup reset cancels from subsequent growth.
    last = max(indices[d] for d in selected if indices[d] <= opening)
    steps = []
    for d in sorted(selected):
        i = indices[d]
        if i < last:
            continue
        names, target = ordered_weights(orders[d])
        require(names == tuple(levels), "Changed crossover holdings")
        if i > last:
            marked = tuple(w*series[i]/series[last] for w,series in zip(previous,levels.values(),strict=True))
            steps.append((marked,target))
        else:
            initial = sum(w*v[opening]/v[last] for w,v in zip(target, levels.values(), strict=True))
        previous, last = target, i
    final = sum(w*v[-1]/v[last] for w,v in zip(previous,levels.values(), strict=True))

    @lru_cache(maxsize=256)
    def factor(hundredths):
        rate = D(hundredths) / 1000000
        growth = final / initial
        for held, weights in steps:
            growth *= _net(held, weights, rate)
        return growth
    return factor


def _crossings(difference):
    """A grid tie alone does not establish a crossing. No extrapolation."""
    def sign(x):
        value = difference(x)
        return 0 if abs(value) <= D("1e-45") else (1 if value > 0 else -1)

    previous = None
    pairs = []
    for fee in FEES:
        hi = fee * 100
        direction = sign(hi)
        if not direction:
            continue
        if previous is not None and direction != previous[1]:
            lo = previous[0]
            while hi-lo > 1:
                mid = (lo+hi)//2
                current = sign(mid)
                if current == 0:
                    lo = hi = mid
                elif current == direction:
                    hi = mid
                else:
                    lo = mid
            pairs.append([f"{D(x)/100:.2f}" for x in (lo,hi)])
        previous = (fee*100, direction)
    return pairs


def evaluate(panel, schedules, accounts):
    """Compare selective with each alternative at one common round of assumed costs."""
    days = history_accounts.sessions()
    require(set(panel) == {*FUNDS,"BIL"} and schedules.keys() == accounts.keys() == set(NAMES),
            "Unexpected crossover scope")
    require(all([r["date"] for r in rows] == days for rows in panel.values()), "Changed crossover calendar")
    levels = {n:[D(r["total_index"]) for r in panel[n]] for n in sorted(panel)}
    require(all(x.is_finite() and x > 0 for col in levels.values() for x in col), "Invalid crossover index")
    indices = {d:i for i,d in enumerate(days)}
    opening = max(i for i,d in enumerate(days) if d < "2011")
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[opening])).days
    with localcontext(Context(prec=75)):
        curves = {n:_curve(indices, levels, opening, schedules[n]) for n in NAMES}
        for name, curve in curves.items():
            require(set(accounts[name]) == set(map(str,FEES)), "Incomplete P43 fee grid")
            for fee in FEES:
                score = accounts[name][str(fee)]["periods"][FULL]
                factor = curve(fee*100)
                _same(score["total_return"], factor-1, "P43 terminal growth")
                _same(score["cagr"], factor**(D("365.25")/elapsed)-1, "P43 annual growth")
        # All paths have identical elapsed time. Growth factors and CAGR
        # therefore have the same ordering, even close to a crossing.
        return {n:_crossings(lambda x: curves["selective"](x)-curve(x))
                for n,curve in curves.items() if n != "selective"}
