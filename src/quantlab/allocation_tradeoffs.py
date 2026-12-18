"""P25.4 net growth and daily drawdown comparisons on continuing accounts."""

from dataclasses import dataclass
from decimal import Context, Decimal as D, localcontext
from itertools import pairwise

from quantlab import strategy_walk
from quantlab.allocation_grid import WEIGHTS
from quantlab.historian import require
from quantlab.research_engine import _ledger_number

_FIXED = tuple(f"fixed_{pct}" for pct in WEIGHTS)
_CONTROLS = ("baseline", "passive", *_FIXED)
_TOLERANCE = D("1e-40")


@dataclass(frozen=True)
class _Month:
    high: D
    low: D
    loss: D
    close: D


def _months(rows, days, boundaries):
    require(isinstance(rows, list) and len(rows) == len(days) and
            all(isinstance(r, dict) and r.get("date") == d for r, d in zip(rows, days, strict=True)),
            "Incomplete or misaligned allocation ledger")
    wealth = [_ledger_number(r, "wealth_usd") for r in rows]
    require(min(wealth) > 0, "Expected positive allocation wealth")
    result = []
    for start, stop in pairwise(boundaries):
        peak, loss = wealth[start], D(0)
        values = wealth[start:stop]
        for value in values:
            peak = max(peak, value)
            loss = max(loss, 1 - value / peak)
        result.append(_Month(peak, min(values), loss, values[-1]))
    return result


def _measure(months, start, stop):
    # Each trough's peak is either in its own month (daily loss above)
    # or earlier. Check the prior peak before including this month's high.
    initial = months[start - 1].close if start else D(10000)
    peak, loss = initial, D(0)
    for month in months[start:stop]:
        loss = max(loss, month.loss, 1 - month.low / peak)
        peak = max(peak, month.high)
    return months[stop - 1].close / initial, loss


def _pair(ewma, control):
    growth = ewma[0] / control[0] - 1
    relief = control[1] - ewma[1]
    if max(abs(growth), abs(relief)) <= _TOLERANCE:
        outcome = "tie"
    elif max(growth, relief) <= _TOLERANCE:
        outcome = "control"
    elif min(growth, relief) >= -_TOLERANCE:
        outcome = "ewma"
    else:
        outcome = "tradeoff"
    return dict(relative_growth=str(growth), drawdown_relief=str(relief), outcome=outcome)


def evaluate(ledgers):
    """Compare EWMA to every control at one cost. Positive gaps favor EWMA.

    Include entry costs on the first day. Later windows start at the preceding
    close, carrying positions forward and resetting only the peak for drawdown.
    """
    require(isinstance(ledgers, dict) and ledgers.keys() == {"ewma", *_CONTROLS},
            "Expected EWMA and all allocation controls")
    days = [d for d in strategy_walk.sessions() if d >= "2017-01-01"]
    boundaries = [i for i, d in enumerate(days) if not i or d[:7] != days[i - 1][:7]] + [len(days)]
    require(len(boundaries) == 109, "Expected 108 allocation months")

    with localcontext(Context(prec=80)):
        paths = {key: _months(rows, days, boundaries) for key, rows in ledgers.items()}

        def period(start, stop):
            recent = _measure(paths["ewma"], start, stop)
            pairs = {key: _pair(recent, _measure(paths[key], start, stop)) for key in _CONTROLS}
            matched = [key for key in _FIXED if pairs[key]["outcome"] in ("control", "tie")]
            return dict(start=days[boundaries[start]], through=days[boundaries[stop] - 1],
                        pairs=pairs, fixed_no_worse=matched)

        full = period(0, 108)
        windows = [period(i - 36, i) for i in range(36, 109)]
    counts = {key: dict(control=0, ewma=0, tie=0, tradeoff=0) for key in _CONTROLS}
    for window in windows:
        for key, pair in window["pairs"].items():
            counts[key][pair["outcome"]] += 1
    return dict(tolerance=str(_TOLERANCE).lower(), full=full, windows=windows, rolling_counts=counts,
                any_fixed_windows=sum(bool(w["fixed_no_worse"]) for w in windows))
