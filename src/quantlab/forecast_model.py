"""P22 trailing volatility forecasts and independent raw-return checks."""

from decimal import Context, Decimal as D, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as F
from itertools import pairwise

from quantlab import strategy_audit, strategy_rules, strategy_walk
from quantlab.historian import require
from quantlab.research_engine import _amount


def _ewma(levels):
    # Newest return first. Center on one observation before taking the
    # weighted mean so even constant nonzero returns have zero dispersion.
    returns = [(b - a) / a for a, b in pairwise(levels)]
    offsets = [r - returns[-1] for r in reversed(returns)]
    decay = [D(".94") ** age for age in range(len(returns))]
    total = sum(decay)
    weights = [w / total for w in decay]
    mean = sum(w * x for w, x in zip(weights, offsets, strict=True))
    variance = sum(w * (x - mean) ** 2 for w, x in zip(weights, offsets, strict=True))
    variance /= 1 - sum(w * w for w in weights)
    sigma = (variance * 252).sqrt() if variance else D(0)
    target = min(D(".80"), D(".10") / sigma) if sigma else D(".80")
    return sigma, target.quantize(D("1e-12"))


def _verify(rows, levels, baseline, ewma, symbol):
    # Rebuild gross returns from ex-date terms. Check each interval because
    # adding a constant to all simple returns would leave both sigmas intact.
    factors = []
    prior = _amount(rows[0].get("close"))
    require(prior > 0, f"Expected positive {symbol} close")
    for row, (a, b) in zip(rows[1:], pairwise(levels), strict=True):
        close, cash, split = (_amount(row.get(key)) for key in ("close", "cash", "split"))
        require(close > 0 and split > 0, f"Expected positive {symbol} close and split")
        factor = F(split) * (F(close) + F(cash)) / F(prior)
        strategy_audit._same(b / a, D(factor.numerator) / D(factor.denominator), f"{symbol} gross return")
        factors.append(factor)
        prior = close

    sigma, target = strategy_audit._estimate("volatility", factors)
    strategy_audit._same(baseline[0], sigma, "baseline volatility")
    require(baseline[1] == target, "Incorrect baseline target")

    # Exact second moment in chronological order, using unnormalized masses.
    masses = [F(47, 50) ** age for age in range(62, -1, -1)]
    total = sum(masses)
    first = sum(w * x for w, x in zip(masses, factors, strict=True))
    second = sum(w * x * x for w, x in zip(masses, factors, strict=True))
    variance = (total * second - first ** 2) * 252 / (total ** 2 - sum(w * w for w in masses))
    sigma = (D(variance.numerator) / D(variance.denominator)).sqrt()
    target = min(D(".8"), D(".1") / sigma) if sigma else D(".8")
    strategy_audit._same(ewma[0], sigma, "EWMA volatility")
    require(ewma[1] == target.quantize(D("1e-12")), "Incorrect EWMA target")


def predict(panel, slots, *, symbol="SPY"):
    """Return paired annualized forecasts and next-close weights for the P19 calendar."""
    days = strategy_walk.sessions()
    require(symbol != "BIL" and set(panel) == {symbol, "BIL"}
            and all([r.get("date") for r in rows] == days for rows in panel.values()),
            "Incomplete forecast sessions")
    # Derive the month boundaries independently of the supplied P19 schedule.
    ends = [i for i, (signal, fill) in enumerate(pairwise(days))
            if fill >= "2017-01-01" and signal[:7] != fill[:7]]
    require(ends and ends[0] >= 63 and len(slots) == len(ends), "Incomplete forecast schedule")
    forecasts = []
    with localcontext(Context(prec=50, rounding=ROUND_HALF_EVEN)):
        for i, slot in zip(ends, slots, strict=True):
            require(slot == dict(window_start=days[i - 63], signal_date=days[i], fill_date=days[i + 1]),
                    "Incorrect forecast window or fill date")
            rows = panel[symbol][i - 63:i + 1]
            levels = tuple(_amount(r.get("total_index"), computed=True) for r in rows)
            baseline = strategy_rules.signal("volatility", levels)
            ewma = _ewma(levels)
            with localcontext(Context(prec=80, rounding=ROUND_HALF_EVEN)):
                _verify(rows, levels, baseline, ewma, symbol)
            forecasts.append(dict(slot, baseline_vol=str(baseline[0]), baseline_weight=str(baseline[1]),
                                  ewma_vol=str(ewma[0]), ewma_weight=str(ewma[1])))
    return forecasts
