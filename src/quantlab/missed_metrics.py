"""P50.3 Compare missed resets with and without subsequent decision changes."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from quantlab import history_accounts
from quantlab.general_gaps import FULL
from quantlab.historian import require

TOL = Fraction(1, 10**10)


def _metrics(row):
    require(isinstance(row, dict) and all(isinstance(row.get(k), str)
            for k in ("cagr", "max_drawdown")), "Missing missed-reset metrics")
    try:
        growth, loss = Decimal(row["cagr"]), Decimal(row["max_drawdown"])
    except InvalidOperation:
        raise ValueError("Invalid missed-reset metric") from None
    require(growth.is_finite() and loss.is_finite() and growth > -1 and 0 <= loss <= 1,
            "Invalid missed-reset metric")
    return Fraction(growth), Fraction(loss)


def summarize(selected, scenarios, paths, case):
    """Rejoining means equal target weights at a shared fill. Wealth may differ."""
    days = history_accounts.sessions()
    months = {d for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]}
    require(isinstance(selected, (set, frozenset)) and days[0] in selected and selected <= months,
            "Invalid original reset schedule")
    scored = {d for d in selected if d >= "2011"}
    require(isinstance(case, dict) and all(isinstance(obj, dict) and obj.keys() == scored
            for obj in (scenarios, paths, case.get("omissions"))) and scored,
            "Incomplete missed-reset comparison")
    require(isinstance(case.get("monthly"), dict) and isinstance(case["monthly"].get("periods"), dict),
            "Missing monthly control")
    control, _ = _metrics(case["monthly"]["periods"].get(FULL))
    changed = rejoined = ahead = fixed_ahead = improved = worsened = 0
    growth = {}
    for missed in sorted(scored):
        dates = scenarios[missed]
        require(isinstance(dates, (set, frozenset)) and dates <= months and missed not in dates,
                "Invalid revised reset schedule")
        changes = (selected - {missed}) ^ dates
        require(all(d > missed for d in changes), "Pre-omission decision changed")
        shared = [d for d in dates & selected if d > missed]
        if shared:
            require(not changes or max(changes) < min(shared), "Schedules diverged after shared reset")
            rejoined += 1
        before, old_loss = _metrics(case["omissions"][missed])
        after, loss = _metrics(paths[missed])
        if changes:
            changed += 1
        else:
            require(abs(after-before) <= TOL and abs(loss-old_loss) <= TOL,
                    "Unchanged decisions produced different results")
        ahead += after-control > TOL
        fixed_ahead += before-control > TOL
        improved += after-before > TOL
        worsened += before-after > TOL
        growth[missed] = after
    return dict(total=len(scored), changed=changed, rejoined=rejoined, ahead=ahead,
                fixed_ahead=fixed_ahead, improved=improved, worsened=worsened,
                low=min(growth, key=growth.get), high=max(growth, key=growth.get))
