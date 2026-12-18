"""P23 concentration of paired P22 account growth and matched drawdown windows."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from math import prod

from quantlab import research_engine
from quantlab.diagnostics import drawdown_detail
from quantlab.historian import require


# Account marks have 50 significant digits. Use the existing independent
# strategy audit tolerance for classifications only. Retain all raw growth.
LOG_TIE = D("1e-40")


def _paths(baseline, ewma):
    require(isinstance(baseline, list) and isinstance(ewma, list) and len(baseline) == len(ewma) > 0,
            "Expected two matched daily ledgers")
    days = ["initial_cash"]
    paths = {"baseline": [D(10000)], "ewma": [D(10000)]}
    for a, b in zip(baseline, ewma, strict=True):
        require(isinstance(a, dict) and isinstance(b, dict) and a.get("date") == b.get("date"),
                "Unmatched ledger dates")
        day = research_engine._date(a.get("date"))
        require(len(days) == 1 or day > days[-1], "Expected strictly increasing sessions")
        days.append(day)
        for path, row in zip(paths.values(), (a, b), strict=True):
            wealth = research_engine._amount(row.get("wealth_usd"), computed=True)
            require(wealth > 0, "Expected positive closing wealth")
            path.append(wealth)
    return days, paths


def _drawdowns(days, paths):
    results = []
    for name, path in paths.items():
        episode = drawdown_detail(days, path)
        if episode is None:
            continue
        start, end = days.index(episode["peak"]), days.index(episode["trough"])
        returns = {f"{key}_return": str(values[end] / values[start] - 1) for key, values in paths.items()}
        results.append(dict(path=name, peak=str(days[start]), trough=str(days[end]),
                            recovery=str(episode["recovery"]) if episode["recovery"] else None, **returns))
    return results


def _decimal(ratio):
    return D(ratio.numerator) / ratio.denominator


def evaluate(baseline, ewma, *, legacy=False):
    """Measure EWMA growth relative to the baseline, including entry costs.

    Omit up to one or three positive months, or all 2020 months, retaining
    the original positions and subsequent returns. Equal ranks favor the
    earlier month. Each drawdown uses the named account's recovery date.
    """
    days, paths = _paths(baseline, ewma)
    # The ratio of closing balances starts at one before the first fill.
    # Exact factors telescope even when a long chain ends in a tie.
    ends = {day.isoformat()[:7]: i for i, day in enumerate(days[1:], 1)}
    previous = Fraction(1)
    factors = {}
    for month, i in ends.items():
        closing = Fraction(paths["ewma"][i]) / Fraction(paths["baseline"][i])
        factors[month] = closing / previous
        previous = closing

    def compound(excluded):
        kept = (factor for month, factor in factors.items() if month not in excluded)
        return str(_decimal(prod(kept, start=Fraction(1)) - 1))

    with localcontext(Context(prec=80)):
        logs = {m: _decimal(factor).ln() for m, factor in factors.items()}
        rows = {m: dict(month=m, log_relative=str(value)) for m, value in logs.items()}
        tolerance = D(0) if legacy else LOG_TIE
        ranks = {m: (factor if abs(logs[m]) > tolerance else 1) for m, factor in factors.items()}
        best = sorted(ranks, key=ranks.get, reverse=True)
        worst = sorted(ranks, key=ranks.get)
        positive = [m for m in best if logs[m] > tolerance]
        gains = sum(logs[m] for m in positive)
        top = sum(logs[m] for m in positive[:3])
        result = dict(months=list(rows.values()), positive_months=len(positive),
                      strongest=[rows[m] for m in best[:3]], weakest=[rows[m] for m in worst[:3]],
                      top3_positive_share=str(top / gains) if gains else None,
                      relative_return=compound(()), without_top1=compound(positive[:1]),
                      without_top3=compound(positive[:3]), without_2020=compound({m for m in factors if m[:4] == "2020"}),
                      drawdowns=_drawdowns(days, paths))
        if not legacy:
            result["tied_months"] = sum(abs(v) <= tolerance for v in logs.values())
        return result
