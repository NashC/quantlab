"""P33 paired relief in maximum drawdown. Positive gaps favor the strategy."""

from decimal import Context, Decimal, localcontext

import numpy as np

from quantlab.historian import require

DRAWS = 2000
TAIL = DRAWS // 20


def _losses(values):
    require(type(values) is np.ndarray and values.shape == (DRAWS,)
            and values.dtype.kind in "fiu" and np.isfinite(values).all()
            and values.min() >= 0 and values.max() <= 1, "Invalid paired drawdowns")
    return [Decimal(str(v)) for v in values]


def compare(strategy, control):
    """Use matched draw indices. Share the remaining tail weight among cutoff ties."""
    with localcontext(Context(prec=50)):
        a, b = _losses(strategy), _losses(control)
        gaps = [y - x for x, y in zip(a, b, strict=True)]
        ordered = sorted(gaps)

        def percentile(p):
            index, remainder = divmod((DRAWS - 1) * p, 100)
            return ordered[index] + (ordered[index+1] - ordered[index]) * remainder / 100

        cutoff = sorted(b)[-TAIL]
        above = [gap for loss, gap in zip(b, gaps) if loss > cutoff]
        tied = [gap for loss, gap in zip(b, gaps) if loss == cutoff]
        mean = (sum(above) + sum(tied) * (TAIL - len(above)) / len(tied)) / TAIL
        return dict(win=str(Decimal(sum(v > 0 for v in gaps)) / DRAWS),
                    tie=str(Decimal(gaps.count(0)) / DRAWS),
                    p05=str(percentile(5)), median=str(percentile(50)),
                    p95=str(percentile(95)), tail_mean=str(mean))
