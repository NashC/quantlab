"""Independent P33 check using wealth products and rank weights."""

from random import Random

import numpy as np

from quantlab.historian import require


def verify(paths, block, draws, scores, pairs):
    n = len(next(iter(paths.values()))) - 1
    rng = Random(3201)
    starts = np.array([[rng.randrange(n) for _ in range(0, n, block)] for _ in range(2000)])
    for name, rows in paths.items():
        factors = 1 + np.array(rows, dtype=float)
        windows = np.lib.stride_tricks.sliding_window_view(np.tile(factors[1:], 2), block)
        losses = []
        for batch in np.split(starts, 40):
            wealth = np.ones((50, n+2))
            wealth[:, 1] = factors[0]
            wealth[:, 2:] = windows[batch].reshape(50, -1)[:, :n]
            wealth = wealth.cumprod(axis=1)
            losses.extend(1 - (wealth / np.maximum.accumulate(wealth, axis=1)).min(axis=1))
        require(np.max(np.abs(draws[name] - losses)) < 2e-12, "Independent loss mismatch")
    summaries(draws, scores, pairs)


def summaries(draws, scores, pairs):
    def check(value, expected):
        require(abs(float(value) - expected) < 2e-12, "Independent P33 summary mismatch")

    for name, values in draws.items():
        row = scores[name]
        ordered = sorted(values)
        check(row["tail_mean"], sum(ordered[-100:])/100)
        check(row["median"], (ordered[999]+ordered[1000])/2)
        check(row["p95"], .95*ordered[1899]+.05*ordered[1900])
        for level in (10,20,30,40):
            check(row["frequencies"][str(level)], np.mean(values >= level/100))
        hits = (values >= .3).astype(float)
        check(row["freq30"], hits.mean())
        check(row["mc_se"], hits.std()/np.sqrt(2000))
    for rule, controls in pairs.items():
        for name, row in controls.items():
            base = draws[name]
            gaps = base - draws[rule]
            check(row["win"], np.mean(gaps > 0))
            check(row["tie"], np.mean(gaps == 0))
            for key, q in (("p05",.05),("median",.5),("p95",.95)):
                check(row[key], np.quantile(gaps,q))
            # Allocate the top 100 ranks proportionally across equal losses.
            ordered = np.sort(base)
            lo = np.searchsorted(ordered,base)
            hi = np.searchsorted(ordered,base,side="right")
            weights = np.clip((hi-1900)/(hi-lo),0,1)
            check(row["tail_mean"], np.average(gaps, weights=weights))
