"""P51.1 Compare each missed decision with uninterrupted trading at the same lag."""
from bisect import bisect_left
from datetime import date
from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.general_gaps import FULL
from quantlab.historian import require
from quantlab.missed_metrics import TOL, _metrics


def _decimal(value):
    return D(value.numerator) / value.denominator


def summarize(case):
    """Report signed harm. A negative worst case means every omission helped.

    Count only differences over 1e-10 in terminal wealth ratio or drawdown
    fraction. Exact ties for the largest signed effect use the earliest date.
    """
    require(isinstance(case, dict) and isinstance(case.get("control"), dict),
            "Missing missed-reset control")
    control = case["control"]
    baseline = control.get("baseline")
    require(isinstance(baseline, dict) and isinstance(baseline.get("periods"), dict),
            "Missing uninterrupted baseline")
    growth, loss = _metrics(baseline["periods"].get(FULL))
    days = history_accounts.sessions()
    first = bisect_left(days, "2011")
    stop = bisect_left(days, "2026")
    elapsed = (date.fromisoformat(days[stop-1]) - date.fromisoformat(days[first-1])).days
    months = {days[i] for i in range(first, stop) if days[i][:7] != days[i-1][:7]}
    paths, fixed = case.get("paths"), control.get("omissions")
    require(isinstance(paths, dict) and isinstance(fixed, dict) and paths
            and paths.keys() == fixed.keys() and paths.keys() <= months,
            "Incomplete or invalid missed-reset dates")
    if "selected" in case:
        selected = case["selected"]
        require(isinstance(selected, list) and all(isinstance(d, str) for d in selected)
                and sorted(set(selected)) == selected
                and paths.keys() == {d for d in selected if d >= "2011"},
                "Changed original decision dates")

    with localcontext(Context(prec=50)):
        years = D(elapsed) / D("365.25")

        def effects(row):
            # Both paths start scoring with identical wealth. Undo annualization
            # on their ratio, using the same calendar as missed_paths.evaluate.
            rate, drawdown = _metrics(row)
            ratio = _decimal((1 + rate) / (1 + growth)) ** years
            return 1 - ratio, drawdown - loss

        details = {}
        behind = deeper = 0
        for day in sorted(paths):
            wealth, draw = effects(paths[day])
            old_wealth, old_draw = effects(fixed[day])
            behind += wealth > TOL
            deeper += draw > TOL
            details[day] = dict(wealth_pct=str(100 * wealth), drawdown_pp=str(_decimal(100 * draw)),
                                fixed_wealth_pct=str(100 * old_wealth),
                                fixed_drawdown_pp=str(_decimal(100 * old_draw)))
        w = max(details, key=lambda day: D(details[day]["wealth_pct"]))
        d = max(details, key=lambda day: D(details[day]["drawdown_pp"]))
        return dict(total=len(paths), behind=behind, deeper=deeper, elapsed_days=elapsed,
                    worst_wealth_date=w, worst_drawdown_date=d,
                    worst_wealth_pct=details[w]["wealth_pct"],
                    worst_drawdown_pp=details[d]["drawdown_pp"], details=details)
