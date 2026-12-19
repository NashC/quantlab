"""P33 paired maximum losses under three circular block lengths."""

from decimal import Decimal
from random import Random

import numpy as np

from quantlab import downside_sample, history_accounts
from quantlab.historian import require

BLOCKS = (63, 126, 252)
DRAWS = 2000
SEED = 3201
_BATCH = 64


def _batches(n, block):
    """Reset the stream per block length and share each draw across accounts."""
    rng = Random(SEED)
    count = (n + block - 1) // block
    offsets = np.arange(block, dtype=np.int32)
    for first in range(0, DRAWS, _BATCH):
        size = min(_BATCH, DRAWS - first)
        starts = np.fromiter((rng.randrange(n) for _ in range(size * count)),
                             dtype=np.int32, count=size * count)
        indices = (starts[:, None] + offsets) % n
        yield first, indices.reshape(size, -1)[:, :n]


def simulate(returns, block):
    """Return 2,000 aligned loss fractions per account, preserving entry once."""
    require(type(block) is int and block in BLOCKS, "Unknown P33 block length")
    require(isinstance(returns, dict) and returns and all(isinstance(k, str) and k for k in returns),
            "Expected named P33 returns")
    n = len(history_accounts.sessions()) - 1
    logs = {}
    for name, path in returns.items():
        require(isinstance(path, list) and len(path) == n + 1
                and all(isinstance(r, Decimal) and r.is_finite() and r > -1 for r in path)
                and path[0] <= 0, "Invalid P33 net path or entry fee")
        values = np.asarray(path, dtype=np.float64)
        require(np.isfinite(values).all() and values.min() > -1, "Unrepresentable daily change")
        logs[name] = np.log1p(values)

    result = {name: np.empty(DRAWS) for name in logs}
    for first, indices in _batches(n, block):
        for name, values in logs.items():
            # Share P32's opening cash and cross-block peak conventions.
            result[name][first:first + len(indices)] = downside_sample._losses(values, indices)
    for losses in result.values():
        np.round(losses, 12, out=losses)
        require(np.all((losses >= 0) & (losses <= 1)), "Invalid P33 loss sample")
    return result
