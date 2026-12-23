"""Optional ETF exposure limits applied after sizing, without reinvestment."""

import numpy as np

from quantlab.archive_rules import _returns
from quantlab.historian import require


def validate(controls):
    require(type(controls) is dict, "Expected ETF limits")
    for key, allowed in (("asset_cap", range(1, 101)), ("flagged_cap", range(101)),
                         ("correlation", (0, *range(50, 100)))):
        require(type(controls.get(key)) is int and controls[key] in allowed, f"Invalid {key}")


def _screen(history, target, limit):
    """Keep earlier picks on positive correlation conflicts, skipping flat series."""
    active = np.flatnonzero(target > 0)
    if not len(active):
        return
    sample = history[-63:, active].T
    # Subtract the first observation before centering to preserve exact constants.
    sample -= sample[:, :1].copy()
    sample -= sample.mean(axis=1, keepdims=True)
    scale = np.linalg.norm(sample, axis=1)
    require(np.isfinite(scale).all(), "Invalid correlation scale")
    kept = np.empty_like(sample)
    count = 0
    for i, j in enumerate(active):
        if scale[i] > 0:
            row = sample[i] / scale[i]
            if not count or np.max(np.einsum("ij,j->i", kept[:count], row)).round(12) <= limit:
                kept[count] = row
                count += 1
                continue
        target[j] = 0.


def _reduce(target, positions, cap):
    total = float(target[positions].sum())
    if total > cap:
        target[positions] *= cap / total


def constrain(history, weights, labels, controls):
    """Use 252 completed returns in pick order. Leave all reductions in cash.

    Exclude flagged positions first when their allowance is zero. Screen the
    remaining positive weights on the last 63 sessions, then proportionally
    trim flagged exposure and finally each asset group, including unknowns.
    Caps are fractions of total portfolio capital at the fill.
    """
    validate(controls)
    history = _returns(history, 252)
    n = history.shape[1]
    require(isinstance(weights, np.ndarray) and not np.ma.isMaskedArray(weights)
            and weights.shape == (n,) and weights.dtype == np.float64
            and np.isfinite(weights).all() and (weights >= 0).all()
            and weights.sum() <= 1+1e-12, "Invalid ETF target weights")
    require(len(labels) == n, "ETF labels do not match positions")
    groups, flagged = {}, []
    for j, label in enumerate(labels):
        require(type(label) is dict and type(label.get("asset")) is str and label["asset"].strip()
                and type(label.get("flagged")) is bool, "Invalid ETF label")
        groups.setdefault(label["asset"], []).append(j)
        if label["flagged"]:
            flagged.append(j)
    target = weights.copy()
    cap = controls["flagged_cap"]
    if cap == 0:
        target[flagged] = 0.
    if controls["correlation"]:
        _screen(history, target, controls["correlation"]/100)
    if 0 < cap < 100:
        _reduce(target, flagged, cap/100)
    if controls["asset_cap"] < 100:
        for positions in groups.values():
            _reduce(target, positions, controls["asset_cap"]/100)
    return target
