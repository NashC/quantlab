"""P48.3 Separate the effect of revised decisions from execution timing."""
from fractions import Fraction

from quantlab import history_accounts, lag_audit, lag_periods
from quantlab.general_gaps import FULL
from quantlab.historian import require


def compare(frozen_dates, revised_dates, frozen, revised, monthly):
    """Compare selections at the same lag using decision dates, including entry."""
    days = history_accounts.sessions()
    monthly_dates = {d for i, d in enumerate(days) if not i or d[:7] != days[i-1][:7]}
    for dates in (frozen_dates, revised_dates):
        require(isinstance(dates, (set, frozenset)) and days[0] in dates and dates <= monthly_dates,
                "Expected monthly decisions including entry")
    scored = {d for d in monthly_dates if d >= "2011-01-01"}
    before, after = frozen_dates & scored, revised_dates & scored
    vs_frozen = lag_periods.compare(frozen, revised)
    vs_monthly = lag_periods.compare(monthly, revised)
    lag_audit.paired(frozen, revised, vs_frozen)
    lag_audit.paired(monthly, revised, vs_monthly)

    # Reconstruct the frozen gap from the underlying growth rates before rounding.
    original_pp = 100 * (Fraction(frozen["periods"][FULL]["cagr"])
                         - Fraction(monthly["periods"][FULL]["cagr"]))
    require(original_pp + Fraction(vs_frozen["growth_pp"]) == Fraction(vs_monthly["growth_pp"]),
            "Inconsistent P48 growth decomposition")
    return dict(added=sorted(after - before), skipped=sorted(before - after),
                frozen_count=len(before), revised_count=len(after),
                warmup_changes=len((frozen_dates ^ revised_dates) - scored),
                vs_frozen=vs_frozen, vs_monthly=vs_monthly)
