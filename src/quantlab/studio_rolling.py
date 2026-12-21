"""Rolling long-only minimum variance with a lagged fit and raw-event audit."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction

import numpy as np

from quantlab import studio_frontier
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount
from quantlab.rotation_allocation import _split


def weights(panel, selected, index, spec):
    """Minimize over the selected simplex. BIL covers only unavoidable residuals."""
    n, pct = spec["lookback"], spec["equity_cap_pct"]
    names = sorted(selected)
    require(type(n) is int and n in (63, 126, 252) and type(index) is int and index > n
            and type(pct) is int and 0 <= pct <= 100, "Invalid rolling settings")
    require(panel.keys() == {*spec["symbols"], "BIL"} and names and "BIL" not in names
            and len(set(names)) == len(names) == spec["top_n"]
            and set(names) <= set(spec["symbols"]), "Invalid minimum variance selection")
    reserve = set(names) <= set(spec["equities"]) and pct < 100
    if reserve:
        names.append("BIL")
    if pct == 0:
        names = [s for s in names if s not in spec["equities"]]
    equity = np.array([s in spec["equities"] for s in names])
    vertices = studio_frontier._vertices(equity, pct/100)
    if reserve and pct:
        vertices = vertices[1:]  # remove the all-reserve vertex to force the fixed residual
    with localcontext(Context(prec=60)):
        samples = []
        for name in names:
            require(index < len(panel[name]), "Missing rebalance session")
            levels = [_amount(row["total_index"], computed=True)
                      for row in panel[name][index-n-1:index]]
            require(len(levels) == n+1 and min(levels) > 0, "Incomplete rolling history")
            samples.append([float(b/a-1) for a, b in zip(levels, levels[1:])])
        require(np.isfinite(samples).all(), "Nonfinite rolling history")
        if len(vertices) == 1:
            w = vertices[0]
        else:
            raw = np.cov(samples, ddof=1)
            cov = .8*raw + .2*np.diag(raw.diagonal())
            require(np.isfinite(cov).all() and np.min(cov.diagonal()) > 0
                    and np.linalg.cond(cov) < 1e12, "Unstable rolling covariance")
            w = studio_frontier._minimum(vertices, cov)
        # Round by group so a binding equity cap is never exceeded by one unit.
        scale = 10**12
        limit = pct*scale//100
        amount = limit if reserve else min(limit, round(float(w[equity].sum())*scale))
        units = {}
        for mask, budget in ((equity, amount), (~equity, scale-amount)):
            if budget:
                parts = {s: D(str(float(v))) for s,v,k in zip(names,w,mask,strict=True) if k and v>0}
                units.update(_split(parts,budget))
        result = {name: D(units.get(name,0))/scale for name in sorted(panel)}
        ordered_weights(result)
        return result


def audit(actual, spec, factors, funds, start, stop):
    """Verify global optimality by minimizing the linearized objective by group."""
    cap = Fraction(spec["equity_cap_pct"],100)
    stocks = set(spec["equities"])
    residual = 1-cap if set(funds) <= stocks else 0
    require(len(funds) == len(set(funds)) == spec["top_n"]
            and set(funds) <= set(spec["symbols"]) and "BIL" not in funds,
            "Invalid rolling audit selection")
    require(start >= 0 and stop-start == spec["lookback"]
            and set(actual) == {*spec["symbols"], "BIL"}
            and sum(map(Fraction, actual.values())) == 1
            and all(v >= 0 and (s in funds or s == "BIL" or v == 0) for s,v in actual.items())
            and Fraction(actual["BIL"]) == residual
            and sum(Fraction(actual[s]) for s in stocks) <= cap, "Invalid rolling allocation")
    names = [s for s in funds if cap or s not in stocks]
    if residual:
        names.append("BIL")
    require(all(len(factors[s]) >= stop for s in names), "Short rolling audit history")
    # Directly compute each asset's covariance with the proposed portfolio.
    matrix = np.array([[float(v-1) for v in factors[s][start:stop]] for s in names])
    require(np.isfinite(matrix).all() and (matrix > -1).all(), "Invalid rolling growth factors")
    matrix -= matrix[:, :1].copy()
    matrix -= matrix.mean(axis=1,keepdims=True)
    w = np.array([float(actual[s]) for s in names])
    squares = (matrix*matrix).sum(axis=1)
    if len(funds) > 1 and len(names) > 1 and not (residual and len(names)==2):
        require(min(squares) > 0, "Degenerate rolling audit history")
    marginal = .8*(matrix @ (w @ matrix)) + .2*squares*w
    costs = dict(zip(names,marginal,strict=True))
    if residual:
        least = costs["BIL"]*float(residual)
        if cap:
            least += float(cap)*min(costs[s] for s in funds)
    else:
        stock = min((v for s,v in costs.items() if s in stocks), default=np.inf)
        other = min((v for s,v in costs.items() if s not in stocks), default=np.inf)
        least = other if stock >= other else (stock if cap == 1 else
                                            float(cap)*stock + float(1-cap)*other)
    require(np.isfinite(marginal).all() and abs(w@marginal-least) <= 1e-10*max(squares),
            "Independent minimum variance mismatch")
