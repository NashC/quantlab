"""P32.1 paired circular block draws of realized net paths, conditional on the archive.

Every path starts with the original entry charge. Resample subsequent net
returns, including their realized trading costs, without re-estimating signals.
The final block is truncated. End-to-start wraparound assumes stationarity.
"""

from decimal import Context, Decimal as D, localcontext
from random import Random

import numpy as np

from quantlab import history_accounts
from quantlab.historian import require

BLOCK = 126
DRAWS = 2000
SEED = 3201
_BATCH = 64
_THRESHOLDS = (10, 20, 30, 40)


def _batches(n):
    """Generate paired offsets into the n holding returns, excluding entry."""
    rng = Random(SEED)
    count = (n + BLOCK - 1) // BLOCK
    for first in range(0, DRAWS, _BATCH):
        size = min(_BATCH, DRAWS - first)
        starts = np.array([rng.randrange(n) for _ in range(size * count)], dtype=np.int32)
        yield ((starts[:, None] + np.arange(BLOCK, dtype=np.int32)) % n).reshape(size, -1)[:, :n]


def _losses(values, indices):
    """Include opening cash in the running peak and carry peaks across blocks."""
    paths = np.empty((len(indices), indices.shape[1] + 1))
    paths[:, 0] = values[0]
    paths[:, 1:] = values[1:][indices]
    np.cumsum(paths, axis=1, out=paths)
    peaks = np.maximum.accumulate(paths, axis=1)
    np.maximum(peaks, 0, out=peaks)
    return -np.expm1((paths - peaks).min(axis=1))


def evaluate(returns, days):
    """Median and p95 use linear quantiles. Compare thresholds at 12 decimal places."""
    require(days == history_accounts.sessions(), "Expected the full P29 calendar")
    require(isinstance(returns, dict) and returns and all(isinstance(k, str) and k for k in returns),
            "Expected named portfolio returns")
    logs = {}
    for name, rows in returns.items():
        require(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(r, D) and r.is_finite() and r > -1 for r in rows)
                and rows[0] <= 0, "Invalid net path or entry fee")
        values = np.asarray(rows, dtype=np.float64)
        require(np.isfinite(values).all() and values.min() > -1, "Unrepresentable daily change")
        logs[name] = np.log1p(values)

    samples = {name: [] for name in logs}
    for indices in _batches(len(days) - 1):
        for name, values in logs.items():
            samples[name].append(_losses(values, indices))

    result = {}
    with localcontext(Context(prec=50)):
        for name, parts in samples.items():
            # Stabilize threshold ties such as 20% after compounding a decline.
            loss = np.round(np.concatenate(parts), 12)
            require(len(loss) == DRAWS and np.all((loss >= 0) & (loss <= 1)), "Invalid drawdown sample")
            median, p95 = np.quantile(loss, [0.5, 0.95], method="linear")
            frequencies = {str(t): str(D(int(np.count_nonzero(loss >= t/100))) / DRAWS) for t in _THRESHOLDS}
            result[name] = dict(median=f"{abs(median):.12f}", p95=f"{abs(p95):.12f}", frequencies=frequencies)
    return result
