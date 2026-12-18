"""P22 audits independent of the forecast scoring and portfolio summary implementations."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F
from itertools import pairwise
from statistics import stdev

from quantlab.historian import require
from quantlab.strategy_audit import _estimate, _same


def _errors(summary, sample, *, omission=False):
    require(summary["window_count"] == len(sample) > 0, "Forecast sample size mismatch")
    baseline, recent = (list(map(abs, values)) for values in zip(*sample, strict=True))
    _same(summary["mae_diff"], (sum(recent) - sum(baseline)) / len(sample), "paired error gap")
    if omission:
        return
    for name, errors, other in (("baseline", baseline, recent), ("ewma", recent, baseline)):
        _same(summary[name + "_mae"], sum(errors) / len(sample), name + " MAE")
        _same(summary[name + "_rmse"], (sum(x*x for x in errors) / len(sample)).sqrt(), name + " RMSE")
        require(summary[name + "_wins"] == sum(x < y for x, y in zip(errors, other, strict=True)),
                "Forecast win count differs")
    require(summary["ties"] == sum(x == y for x, y in zip(baseline, recent, strict=True)),
            "Forecast tie count differs")


def verify_accuracy(spy, predictions, accuracy):
    """Use first sessions of new months and raw ex-date terms, without slicing the stored return series."""
    starts = [i for i in range(1, len(spy)) if spy[i]["date"] >= "2017-01-01"
              and spy[i]["date"][:7] != spy[i - 1]["date"][:7]]
    windows = accuracy["windows"]
    require(len(starts) == len(predictions) == len(windows) + 1 == 108
            and [spy[i]["date"] for i in starts] == [p["fill_date"] for p in predictions]
            and accuracy["excluded_fill_date"] == spy[starts[-1]]["date"], "Misaligned fill calendar")
    with localcontext(Context(prec=75)):
        samples = []
        for (left, right), p, w in zip(pairwise(starts), predictions[:-1], windows, strict=True):
            require(w["signal_date"] == p["signal_date"] == spy[left-1]["date"]
                    and w["fill_date"] == spy[left]["date"] and w["next_fill_date"] == spy[right]["date"]
                    and w["return_count"] == right - left, "Incorrect holding window")
            factors = [F(b["split"]) * (F(b["close"]) + F(b["cash"])) / F(a["close"])
                       for a, b in pairwise(spy[left:right + 1])]
            sigma, _ = _estimate("volatility", factors)
            _same(w["realized_vol"], sigma, "realized volatility from raw actions")
            errors = []
            for method in ("baseline", "ewma"):
                forecast = p[method + "_vol"]
                require(w[method + "_vol"] == forecast, "Forecast attached to the wrong period")
                # Compare at published precision so exact ties remain ties.
                error = D(forecast) - D(w["realized_vol"])
                _same(w[method + "_error"], error, "signed forecast error")
                _same(w[method + "_abs_error"], abs(error), "absolute forecast error")
                errors.append(error)
            _same(w["abs_error_diff"], abs(errors[1]) - abs(errors[0]), "paired absolute error")
            samples.append((w["fill_date"][:4], errors))
        _errors(accuracy["overall"], [e for _, e in samples])
        for year in {y for y, _ in samples}:
            _errors(accuracy["by_fill_year"][year], [e for y, e in samples if y == year])
            _errors(accuracy["leave_one_year_out"][year], [e for y, e in samples if y != year], omission=True)


def verify_sleeve(path, sigma):
    """Check SPY contribution from marked dollars before the current trade."""
    with localcontext(Context(prec=70)):
        changes = [(D(b["sleeves"]["SPY"]["marked_usd"]) - D(a["sleeves"]["SPY"]["after_usd"]))
                   / D(a["wealth_usd"]) for a, b in pairwise(path)]
        _same(sigma, stdev(changes) * D(252).sqrt(), "SPY sleeve volatility")
