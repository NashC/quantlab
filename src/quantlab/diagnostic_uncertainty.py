"""P23 descriptive sensitivity of paired P22 differences to resampling months."""

from decimal import Context, Decimal as D, localcontext
from random import Random

from quantlab.historian import require

BLOCKS = (3, 6, 12)
REPLICATES = 5000
SEED = 2303


def _estimate(total, n, metric):
    if not total:
        return "0"
    with localcontext(Context(prec=50)):
        if metric == "mae":
            return str(total / n)
        # Preserve significant digits when subtracting one near zero.
        with localcontext() as ctx:
            ctx.prec += 10 + max(0, -total.adjusted())
            growth = (12 * total / n).exp() - 1
        return str(+growth)


def _interval(values, months, metric, rng, tolerance):
    n = len(values)
    count, tail = divmod(n, months)
    circular = values + values[:months - 1]
    full = [sum(circular[i:i + months]) for i in range(n)]
    # Truncate the final independent draw to retain exactly 107 MAE windows.
    partial = [sum(circular[i:i + tail]) for i in range(n)] if tail else []
    totals = []
    for _ in range(REPLICATES):
        total = sum(full[rng.randrange(n)] for _ in range(count))
        if tail:
            total += partial[rng.randrange(n)]
        totals.append(total)

    # Both statistics increase with the sum and preserve its sign. Evaluate
    # exp only at the empirical inverse CDF endpoints (ranks 125 and 4875).
    totals.sort()
    cut = REPLICATES // 40
    favorable = sum(t < 0 for t in totals) if metric == "mae" else sum(t > n * tolerance for t in totals)
    return dict(months=months, lower=_estimate(totals[cut - 1], n, metric),
                upper=_estimate(totals[-cut - 1], n, metric),
                favorable_fraction=str(D(favorable) / REPLICATES))


def evaluate(values, *, metric, growth_tolerance=D(0)):
    """Bootstrap chronological EWMA minus baseline differences in circular blocks.

    MAE uses absolute error differences. Growth uses monthly log growth
    differences converted to annual relative growth. Strict improvements
    count toward the descriptive fraction, which is not a p-value.
    """
    require(metric in ("mae", "growth"), "Unknown paired metric")
    require(isinstance(growth_tolerance, D) and growth_tolerance.is_finite()
            and growth_tolerance >= 0 and (metric == "growth" or growth_tolerance == 0),
            "Invalid monthly log growth tolerance")
    n = 107 if metric == "mae" else 108
    require(isinstance(values, (list, tuple)) and len(values) == n,
            f"Expected {n} chronological paired differences")
    require(all(isinstance(v, D) and v.is_finite() for v in values), "Expected finite Decimal differences")
    # Allow for all decimal places and three extra digits for summing up
    # to 108 observations. Cancellation must not turn ties into wins.
    digits = max(v.adjusted() for v in values) - min(v.as_tuple().exponent for v in values) + 4
    rng = Random(SEED)
    with localcontext(Context(prec=max(50, digits))):
        return dict(metric=metric, observations=n, estimate=_estimate(sum(values), n, metric),
                    replicates=REPLICATES, seed=SEED,
                    blocks=[_interval(values, months, metric, rng, growth_tolerance) for months in BLOCKS])
