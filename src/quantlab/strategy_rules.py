"""Fixed P19 SPY signals. The unallocated weight goes to BIL at the next eligible fill."""

from decimal import Context, Decimal, DecimalException, ROUND_HALF_EVEN, localcontext
from itertools import pairwise

LOOKBACK = {"momentum": 252, "volatility": 63}  # return intervals, not closing marks
_CAP = Decimal("0.8")
_TARGET = Decimal("0.10")
_STEP = Decimal("1e-12")


def signal(rule: str, levels: tuple[Decimal, ...], *, lookback: int | None = None) -> tuple[Decimal, Decimal]:
    """Return the measured statistic and target SPY fraction as decimals.

    Supply consecutive reconstructed SPY total-return levels ending at the
    decision close. The optional lookback changes only the interval count.
    The caller enforces the calendar and delays execution.
    Momentum uses a strictly positive trailing return. Volatility targets 10%
    annualized SPY risk using sample dispersion of daily simple returns.
    Neither rule borrows. BIL risk and covariance are outside the sizing rule.
    """
    if not isinstance(rule, str) or rule not in LOOKBACK:
        raise ValueError("Unknown SPY strategy rule")
    periods = LOOKBACK[rule] if lookback is None else lookback
    if type(periods) is not int or periods < 2:
        raise ValueError("Expected a lookback of at least two return intervals")
    if len(levels) <= periods:
        raise ValueError(f"{rule} needs {periods + 1} closing levels")
    window = levels[-(periods + 1):]
    if any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in window):
        raise ValueError("Expected finite positive Decimal levels")

    try:
        with localcontext(Context(prec=50, rounding=ROUND_HALF_EVEN)):
            if rule == "momentum":
                statistic = (window[-1] - window[0]) / window[0]
                weight = _CAP if statistic > 0 else Decimal(0)
            else:
                returns = [(b - a) / a for a, b in pairwise(window)]
                # Center first so a constant nonzero growth rate gives exactly zero dispersion.
                offsets = [r - returns[0] for r in returns]
                mean = sum(offsets) / periods
                variance = sum((x - mean) ** 2 for x in offsets) / (periods - 1)
                statistic = (variance * 252).sqrt()
                weight = _CAP if not statistic else min(_CAP, _TARGET / statistic)
            return statistic, weight.quantize(_STEP)
    except DecimalException as exc:
        raise ValueError("Signal calculation exceeded decimal range") from exc
