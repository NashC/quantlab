"""P31.3 retrospective attribution with matched average holdings across all funds."""

from decimal import Context, Decimal as D, localcontext

import numpy as np

from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require


def exposure(rows):
    """Use the closing positions that earned each subsequent daily return."""
    require(len(rows) > 1, "No holding intervals")
    with localcontext(Context(prec=60)):
        means = {s: sum(D(r["sleeves"][s]["weight"]) for r in rows[:-1]) / (len(rows)-1)
                 for s in sorted(UNIVERSE)}
        require(all(0 <= v <= 1 for v in means.values()) and abs(sum(means.values())-1) < D("1e-40"),
                "Invalid mean holdings")
        return means


def match(panel, days, target):
    """Solve for monthly targets whose drifted weights reproduce the original time averages."""
    symbols = sorted(UNIVERSE)
    require(set(target) == set(panel) == set(symbols) and len(days) > 1, "Missing match inputs")
    levels = np.array([[float(r["total_index"]) for r in panel[s]] for s in symbols]).T
    require(levels.shape == (len(days), len(symbols)) and np.isfinite(levels).all() and levels.min() > 0,
            "Invalid growth paths")
    starts = np.maximum.accumulate([i if not i or d[:7] != days[i-1][:7] else 0 for i, d in enumerate(days)])
    relative = levels[:-1] / levels[starts[:-1]]
    goal = np.array([float(target[s]) for s in symbols])
    require(goal.min() >= 0 and abs(goal.sum()-1) < 1e-12, "Invalid exposure target")
    w = goal.copy()
    for _ in range(80):
        values = relative * w
        achieved = (values / values.sum(axis=1, keepdims=True)).mean(axis=0)
        if np.max(abs(achieved-goal)) < 1e-12:
            break
        active = goal > 0
        w[active] *= goal[active] / achieved[active]
        w /= w.sum()
    else:
        raise ValueError("Exposure match failed to converge")
    with localcontext(Context(prec=50)):
        weights = {s: D(str(float(v))).quantize(D("1e-15")) for s, v in zip(symbols, w, strict=True)}
        weights[max(weights, key=weights.get)] += 1 - sum(weights.values())
    return weights


def check(goal, rows):
    actual = exposure(rows)
    error = max(abs(actual[k] - goal[k]) for k in goal)
    require(error <= D("1e-10"), "Restated holdings differ from original exposure")
    return str(error)
