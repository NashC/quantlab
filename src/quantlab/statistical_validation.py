"""Paired circular-block inference for one predeclared parameter grid."""
import argparse
from datetime import date, timedelta
from numbers import Real
from decimal import Decimal

import numpy as np

from quantlab.codec import digest, json_bytes


def holm(probabilities):
    """Step-down family-wise correction in original order, valid under dependence."""
    p = np.asarray(probabilities, dtype=float)
    if p.ndim != 1 or not p.size or not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError("Expected a nonempty vector of probabilities")
    order = p.argsort(kind="stable")
    adjusted = np.empty_like(p)
    adjusted[order] = np.minimum(1, np.maximum.accumulate(p[order] * np.arange(p.size, 0, -1)))
    return adjusted.tolist()


def _means(x, draws, block, seed):
    """Use prefix sums to avoid a paths × dates × strategies allocation."""
    n, width = x.shape
    full, tail = divmod(n, block)
    sums = np.vstack([np.zeros(width), np.cumsum(np.vstack([x, x[:block]]), axis=0)])
    rng = np.random.Generator(np.random.PCG64(seed))
    results = np.empty((draws, width))
    # Bound the gather operation independently of the number of draws.
    batch = max(1, 500_000 // (full * width))
    for i in range(0, draws, batch):
        stop = min(i + batch, draws)
        starts = rng.integers(n, size=(stop - i, full + bool(tail)))
        main = starts[:, :full]
        total = (sums[main + block] - sums[main]).sum(axis=1)
        if tail:
            final = starts[:, -1]
            total += sums[final + tail] - sums[final]
        results[i:stop] = total / n
    return results


def validate_grid(sessions, benchmark, variants, *, block=21, draws=4999, seed=54, alpha=0.05):
    """Compare aligned daily net simple returns keyed by date. Parameters are numeric."""
    dates = list(sessions)
    if (not all(isinstance(d, str) and date.fromisoformat(d).isoformat() == d for d in dates)
            or dates != sorted(set(dates))):
        raise ValueError("Supply unique daily ISO session dates in ascending order")
    if (not isinstance(variants, dict) or not 2 <= len(variants) <= 100
            or any(type(p) not in (int, float) or not np.isfinite(float(p)) for p in variants)):
        raise ValueError("Supply 2–100 distinct finite numeric parameter settings")
    if (type(block) is not int or block < 1 or len(dates) < max(30, block * 10)
            or type(draws) is not int or not 999 <= draws <= 100_000
            or type(seed) is not int or seed < 0 or type(alpha) is not float or not 0 < alpha < 1):
        raise ValueError("Check block length, sample size, draws, seed and alpha")
    grid = sorted(variants)

    def series(values):
        if not isinstance(values, dict) or values.keys() != set(dates):
            raise ValueError("Each series must match the entire session grid")
        if any(not isinstance(v, (Real, Decimal)) or isinstance(v, bool)
               or (isinstance(v, Decimal) and not v.is_finite()) or not -1 <= v <= 100 for v in values.values()):
            raise ValueError("Expected daily simple return fractions in [-1,100]")
        return np.array([values[d] for d in dates], dtype=float)

    base = series(benchmark)
    panel = np.column_stack([series(variants[p]) for p in grid])
    identity = digest(json_bytes([dates, base.tolist(), grid, panel.tolist()]))
    x = panel - base[:, None]
    estimates = x.mean(axis=0)
    # Center before forming prefix sums. Large common offsets otherwise
    # manufacture a small spread even for perfectly constant excess returns.
    centered = x - x[0]
    centered -= centered.mean(axis=0)
    errors = _means(centered, draws, block, seed)
    # Recenter each column on the boundary of H0: mean excess <= 0.
    # Include ties, tolerating summation noise at machine precision.
    tol = 64 * np.finfo(float).eps * np.maximum(1, np.max(abs(x), axis=0))
    counts = (errors >= estimates - tol).sum(axis=0)
    p = (counts + 1) / (draws + 1)
    low, high = np.quantile(errors, [alpha / 2, 1 - alpha / 2], axis=0)
    # Constant series and periodic data can have zero bootstrap variation.
    # Keep the trial in the family and withhold inference for that column.
    degenerate = np.ptp(errors, axis=0) <= tol
    # Every column uses the same sampled dates. A common absolute error
    # radius gives simultaneous bands in daily return units for the grid.
    radius = None
    if not degenerate.all():
        largest = np.max(np.abs(errors[:, ~degenerate]), axis=1)
        radius = float(np.quantile(largest, 1 - alpha, method="higher"))
    p[degenerate] = 1
    adjusted = holm(p)
    rows = []
    for i, param in enumerate(grid):
        mean = float(estimates[i])
        previous = None if i == 0 else float(estimates[i - 1])
        rows.append(dict(parameter=param, mean_daily_excess=mean,
                         change_from_previous=None if i == 0 else mean - previous,
                         sign_reversal=None if i == 0 else mean * previous < 0,
                         status="NO_VARIATION" if degenerate[i] else "ESTIMATED",
                         basic_ci=None if degenerate[i] else [float(mean - high[i]), float(mean - low[i])],
                         simultaneous_ci=None if degenerate[i] else [mean - radius, mean + radius],
                         p_one_sided=None if degenerate[i] else float(p[i]),
                         p_holm=None if degenerate[i] else adjusted[i],
                         reject_nonpositive=bool(not degenerate[i] and adjusted[i] <= alpha)))
    return dict(schema=2, purpose="exploratory_inference", research_authorized=False,
                input_sha256=identity, first=dates[0], through=dates[-1], sessions=len(dates),
                settings=dict(seed=seed, draws=draws, block=block, alpha=alpha, family_size=len(grid)),
                simultaneous_radius=radius, estimated_trials=int((~degenerate).sum()),
                holm_resolution_sufficient=len(grid) / (draws + 1) <= alpha,
                min_adjusted_first_p=min(1., len(grid) / (draws + 1)), trials=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", choices=["demo"])
    parser.add_argument("--block", type=int, default=21)
    parser.add_argument("--seed", type=int, default=54)
    args = parser.parse_args()
    dates = [str(date(2000, 1, 1) + timedelta(days=i)) for i in range(504)]
    rng = np.random.default_rng(414)
    base = rng.normal(.0002, .01, len(dates))
    common = rng.normal(0, .002, len(dates))
    grid = {p: dict(zip(dates, base + common + rng.normal(.0001, .001, len(dates)), strict=True))
            for p in (10, 20, 30, 40)}
    result = validate_grid(dates, dict(zip(dates, base, strict=True)), grid, block=args.block, seed=args.seed)
    print(json_bytes(dict(synthetic=True, **result)).decode(), end="")


if __name__ == "__main__":
    main()
