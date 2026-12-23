"""Equal-slot ETF replacement using a complete signal-time ranking."""
import numpy as np

from quantlab.archive_rules import _returns
from quantlab.etf_limits import validate
from quantlab.historian import require


def select(history, labels, top_n, controls):
    """Take whole slots in ranking order, leaving unfilled slots in cash.

    Asset and flagged limits apply to total capital. Correlation is signed
    and checked only against accepted ETFs over the last 63 completed returns.
    """
    validate(controls)
    history = _returns(history, 252)
    n = history.shape[1]
    require(type(top_n) is int and 1 <= top_n <= 10000, "Invalid ETF slot count")
    require(len(labels) == n and all(
        type(row) is dict and type(row.get("asset")) is str and row["asset"].strip()
        and type(row.get("flagged")) is bool for row in labels), "Invalid ETF labels")
    # Count slots instead of summing floating-point weights at cap boundaries.
    per_asset = controls["asset_cap"] * top_n // 100
    flagged_left = controls["flagged_cap"] * top_n // 100
    limit = controls["correlation"] / 100
    target = np.zeros(n)
    sizes = {}
    count = 0
    if limit:
        kept = np.empty((min(top_n, n), 63))
    for j, label in enumerate(labels):
        asset, flagged = label["asset"], label["flagged"]
        if sizes.get(asset, 0) >= per_asset or (flagged and not flagged_left):
            continue
        if limit:
            sample = history[-63:, j] - history[-63, j]
            sample -= sample.mean()
            scale = np.linalg.norm(sample)
            require(np.isfinite(scale), "Invalid correlation scale")
            if not scale:
                continue
            sample /= scale
            if count and np.max(np.einsum("ij,j->i", kept[:count], sample)).round(12) > limit:
                continue
            kept[count] = sample
        sizes[asset] = sizes.get(asset, 0) + 1
        flagged_left -= flagged
        target[j] = 1 / top_n
        count += 1
        if count == top_n:
            break
    return target
