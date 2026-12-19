"""P33 loss severity and conditional Monte Carlo error for fixed 2,000-draw samples."""

from decimal import Context, Decimal as D, localcontext

import numpy as np

from quantlab.historian import require


def summarize(losses):
    """Average exactly 100 worst draws, even when the 95th percentile has ties.

    The plug-in standard error describes simulation noise conditional on the
    archived paths and block design. It excludes historical estimation error.
    """
    require(isinstance(losses, np.ndarray) and losses.shape == (2000,)
            and losses.dtype.kind in "fiu" and np.all((losses >= 0) & (losses <= 1)),
            "Expected 2000 finite drawdown fractions")
    values = np.round(losses.astype(np.float64), 12)
    median, p95 = np.quantile(values, [0.5, 0.95], method="linear")
    with localcontext(Context(prec=50)):
        frequencies = {str(t): str(D(int(np.count_nonzero(values >= t/100))) / 2000)
                       for t in (10, 20, 30, 40)}
        freq = D(frequencies["30"])
        se = (freq * (1 - freq) / 2000).sqrt()
        worst = np.partition(values, 1900)[1900:]
        mean = sum(D(f"{abs(v):.12f}") for v in worst) / 100
        return dict(median=f"{abs(median):.12f}", p95=f"{abs(p95):.12f}",
                    tail_mean=f"{mean:.14f}", freq30=frequencies["30"],
                    mc_se=f"{se:.12f}", frequencies=frequencies)
