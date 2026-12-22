"""Synthetic Toronto sleeve viewed alongside a constant USD sleeve at union closes."""
from datetime import date, datetime
from decimal import Context, Decimal, localcontext

from quantlab import studio_fx
from quantlab.calendar import xnys
from quantlab.historian import require


def _schedule():
    toronto = studio_fx._closes()
    first, last = date(2024, 12, 31), date(2025, 12, 31)
    cal = xnys(first, last)
    ny = {s.date().isoformat(): cal.session_close(s).to_pydatetime()
          for s in cal.sessions_in_range(first, last)}
    days = sorted(toronto.keys() | ny.keys())
    joint = [d for d in days if d in toronto and toronto[d] == ny.get(d)]
    require(joint and joint[0] == days[0], "Missing joint opening mark")
    return toronto, ny, days, joint


def rehearse(targets_bp, fee_bp=5, conversion_bp=10):
    """Only a common close can generate a signal or fill a previously frozen order."""
    toronto, ny, days, joint = _schedule()
    next_joint = dict(zip(joint[:-1], joint[1:], strict=True))
    require(type(targets_bp) is dict and targets_bp.keys() <= next_joint.keys(),
            "Signal needs a simultaneous close and a later joint fill")
    signals = {next_joint[d]: d for d in targets_bp}
    # Translate precommitted targets to the CAD engine's next-local-close interface.
    local = list(toronto)
    prior = dict(zip(local[1:], local[:-1], strict=True))
    scheduled = {prior[fill]: targets_bp[signal] for fill, signal in signals.items()}
    account = studio_fx.rehearse(scheduled, fee_bp, conversion_bp)
    require([r["day"] for r in account["rows"]] == local, "Missing Toronto mark")
    marks = dict(zip(local, account["rows"], strict=True))
    rows = []
    for day in days:
        cutoff = max(c[day] for c in (toronto, ny) if day in c)
        if day in toronto:
            mark = marks[day]
            t = toronto[day]
            observed = datetime.fromisoformat(mark["observed_utc"])
            available = datetime.fromisoformat(mark["available_utc"])
            require(observed.tzinfo is not None and available.tzinfo is not None
                    and observed <= available <= t and (t-observed).total_seconds() <= 3600,
                    "Late or stale Toronto FX input")
            require(mark["close_utc"] == t.isoformat() and
                    datetime.fromisoformat(mark["available_utc"]) <= t, "Late Toronto input")
        if day in ny:
            n = ny[day]
        require(max(t, n) == cutoff, "Invalid valuation time")
        with localcontext(Context(prec=50)):
            value = Decimal(mark["mark_usd"]) + Decimal(10000)
        rows.append(dict(day=day, cutoff_utc=cutoff.isoformat(),
                         fx_age_seconds=int((cutoff-observed).total_seconds()),
                         xtse_utc=t.isoformat(), xnys_utc=n.isoformat(),
                         xtse_age_seconds=int((cutoff-t).total_seconds()),
                         xnys_age_seconds=int((cutoff-n).total_seconds()),
                         joint_close=t == n == cutoff, signal_for_fill=signals.get(day),
                         xtse_mark_usd=mark["mark_usd"], combined_usd=format(value,"f")))
    return dict(synthetic=True, performance_enabled=False, research_authorized=False,
                calendar_version=account["calendar_version"], joint_closes=len(joint),
                xnys_constant_usd="10000", toronto_funding_usd=account["paid_usd"], rows=rows)
