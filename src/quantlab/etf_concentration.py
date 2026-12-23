"""Concentration of an ETF target at the signal close."""
from collections import defaultdict

import numpy as np

from quantlab.historian import require


def _pairs(sample):
    """Unweighted signed Pearson correlations. Skip undefined constant pairs."""
    moving = np.ptp(sample, axis=0) > 0
    n = int(moving.sum())
    count = n * (n - 1) // 2
    result = dict(pair_count=count, constant_count=len(moving)-n,
                  mean_correlation=None, max_correlation=None)
    if count:
        x = sample[:, moving].T
        x -= x.mean(axis=1, keepdims=True)
        x /= np.linalg.norm(x, axis=1, keepdims=True)
        # Limit temporary storage to one strip even for full-universe allocations.
        high, total = -1., 0.
        for start in range(0, n, 256):
            stop = min(start + 256, n)
            block = x[start:stop] @ x[:stop].T
            rows, cols = np.triu_indices(stop-start)
            block[rows, cols+start] = 0.
            total += float(block.sum())
            block[rows, cols+start] = -1.
            high = max(high, float(block.max()))
        result.update(mean_correlation=float(np.clip(total/count, -1., 1.)),
                      max_correlation=min(high, 1.))
    return result


def measure(history, weights, labels):
    """Use the last 63 completed returns. Weights are fractions of total capital.

    Effective count uses invested weights normalized to exclude cash. Unknown
    assets remain a visible group. Flagged and unreviewed can overlap.
    """
    require(isinstance(history, np.ndarray) and not np.ma.isMaskedArray(history)
            and history.shape == (252, len(labels)) and history.dtype.kind in "iuf"
            and np.isfinite(history).all() and (history > -1).all(), "Invalid signal history")
    require(isinstance(weights, np.ndarray) and not np.ma.isMaskedArray(weights)
            and weights.shape == (len(labels),) and weights.dtype.kind in "iuf"
            and np.isfinite(weights).all() and (weights >= 0).all()
            and weights.sum() <= 1 + 1e-12, "Invalid target weights")
    held = np.flatnonzero(weights)
    invested = float(weights.sum())
    normalized = weights[held] / invested if invested else None
    assets = defaultdict(float)
    flagged = unreviewed = 0.
    for i in held:
        label = labels[i]
        asset = (label["asset"] or "").strip()
        if asset.casefold() in {"", "unknown", "unclassified"}:
            asset = "Unknown"
        weight = float(weights[i])
        assets[asset] += weight
        if label["flagged"]:
            flagged += weight
        if not label["reviewed"]:
            unreviewed += weight
    largest = min(assets, key=lambda name: (-assets[name], name), default="None")
    return dict(largest_asset=largest, asset_weight=assets.get(largest, 0.),
                unknown_weight=assets.get("Unknown", 0.), unreviewed_weight=unreviewed,
                flagged_weight=flagged, invested_weight=invested,
                effective_count=1/float(normalized @ normalized) if invested else 0.,
                **_pairs(history[-63:, held].astype(np.float64, copy=False)))
