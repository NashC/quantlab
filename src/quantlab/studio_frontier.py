"""Long-only training frontier at the first fill. No realized performance."""
from decimal import Context, localcontext

import numpy as np

from quantlab import rotation_dates, rotation_rules
from quantlab.historian import require
from quantlab.research_engine import _amount


def _vertices(equity, cap):
    """Extreme portfolios of a fully invested simplex with one group cap."""
    units = np.eye(len(equity))
    if cap == 1 or not equity.any():
        return units
    bonds = units[~equity]
    if cap == 0:
        return bonds
    return np.vstack([bonds, *(cap * e + (1-cap) * bonds for e in units[equity])])


def _section(vertices, returns, target):
    # Every extreme portfolio on this return plane is either a vertex
    # or a crossing of the plane with a segment between two vertices.
    scores = vertices @ returns
    same = np.abs(scores-target) <= 1e-12
    low = np.flatnonzero((scores < target) & ~same)
    high = np.flatnonzero((scores > target) & ~same)
    i, j = np.repeat(low, len(high)), np.tile(high, len(low))
    t = ((target-scores[i]) / (scores[j]-scores[i]))[:, None]
    return np.vstack([vertices[same], (1-t)*vertices[i] + t*vertices[j]])


def _minimum(vertices, cov):
    """Minimum norm in the convex hull, with a global linear optimality check."""
    matrix = cov / np.max(np.diag(cov))
    support = vertices[:1]
    mix = np.ones(1)
    for _ in range(250):
        w = mix @ support
        marginal = matrix @ w
        best = vertices[np.argmin(vertices @ marginal)]
        if (w-best) @ marginal <= 1e-12:
            return w
        support = np.vstack([support, best])
        mix = np.append(mix, 0.)
        # Minimize over the affine hull. If a coefficient would turn
        # negative, move to that boundary and drop the binding vertex.
        while len(support) > 1:
            delta = support[1:] - support[0]
            a = np.linalg.lstsq(delta @ matrix @ delta.T,
                                -delta @ matrix @ support[0], rcond=None)[0]
            candidate = np.r_[1-a.sum(), a]
            outside = candidate < 0
            if not outside.any():
                mix = candidate
                break
            step = np.min(mix[outside] / (mix[outside]-candidate[outside]))
            mix += step*(candidate-mix)
            keep = mix > 1e-14
            support, mix = support[keep], mix[keep]
            mix /= mix.sum()
    raise ValueError("Frontier did not converge")


def analyze(panel, spec, index):
    """Fit the whole eligible universe, independent of ranking and sizing rules.

    BIL is reserved for an unavoidable shortfall when every asset is equity.
    Annualized arithmetic means and fitted volatility are gross estimates.
    """
    spec = rotation_rules.validate(spec)
    names = spec["symbols"]
    days = rotation_dates.sessions(spec)
    n = spec["lookback"]
    require(type(index) is int and index == days.index(rotation_dates.entry(spec))
            and index > n, "Expected first fill after warm-up")
    require(isinstance(panel, dict) and panel.keys() == {*names, "BIL"}, "Invalid frontier panel")
    cap = spec["equity_cap_pct"]/100
    if len(spec["equities"]) == len(names) and cap < 1:
        names = names + ["BIL"]
    equity = np.array([s in spec["equities"] for s in names])
    start = index-n-1
    observations = []
    with localcontext(Context(prec=50)):
        for s in names:
            rows = panel[s][start:index]
            require([r.get("date") for r in rows] == days[start:index], "Incomplete frontier window")
            levels = [_amount(r.get("total_index"), computed=True) for r in rows]
            require(min(levels) > 0, "Nonpositive index level")
            observations.append([float((b-a)/a) for a,b in zip(levels, levels[1:])])
    sample = np.array(observations)
    require(np.isfinite(sample).all() and np.max(abs(sample)) < 1e10, "Invalid frontier return")
    mu = 252 * sample.mean(axis=1)
    raw = 252 * np.cov(sample, ddof=1)
    cov = .8 * raw + .2 * np.diag(raw.diagonal())
    vertices = _vertices(equity, cap)
    if names[-1] == "BIL" and cap > 0:
        vertices = vertices[1:]  # fixed reserve only
    # A zero equity cap can force weights to zero. Flat excluded series
    # must neither block the feasible portfolio nor distort solver tolerances.
    active = vertices.any(axis=0)
    eligible = cov[np.ix_(active, active)]
    require(np.all(eligible.diagonal() > 0) and np.linalg.cond(eligible) < 1e12,
            "Unstable frontier covariance")
    cov[~active,:] = cov[:,~active] = 0
    minimum = _minimum(vertices, cov)
    low, high = float(mu @ minimum), float(np.max(vertices @ mu))
    points = []
    targets = np.linspace(low, high, 11) if high-low > 1e-10 else [low]
    for i, target in enumerate(targets):
        weight = minimum if i == 0 else _minimum(_section(vertices, mu, target), cov)
        risk = float(np.sqrt(weight @ cov @ weight))
        require(weight.min() >= 0 and abs(weight.sum()-1) < 1e-10
                and weight[equity].sum() <= cap+1e-10
                and abs(mu @ weight-target) < 1e-9
                and (not i or risk >= points[-1]["volatility"]-1e-9), "Frontier verification failed")
        weights = dict(zip(names, weight.tolist(), strict=True))
        weights.setdefault("BIL", 0.)
        points.append(dict(weights=weights, volatility=risk, expected_return=float(mu @ weight)))
    return dict(points=points, start=days[start], through=days[index-1],
                observations=n, shrinkage=.2, training_only=True)
