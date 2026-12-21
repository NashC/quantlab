"""P52.2 independently verify downside matching from total-return index levels."""

from decimal import Context, Decimal as D, InvalidOperation, ROUND_HALF_EVEN, localcontext

from quantlab import history_accounts, lag_execution
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount


def _risk(value, expected):
    require(isinstance(value, str) and 0 < len(value) <= 150, "Missing P52 risk")
    try:
        actual = D(value)
    except InvalidOperation:
        raise ValueError("Invalid P52 risk") from None
    require(actual.is_finite() and actual >= 0 and
            (actual == expected or (expected > 0 and abs(actual - expected) <= expected * D("1e-35"))),
            "Incorrect P52 risk")


def _allocation(row, names, reserve):
    ordered_weights(row)
    units, extra = divmod(10**24 - int(reserve.scaleb(24)), len(names))
    require(row["BIL"] == reserve and all(row[k].scaleb(24) == units + (rank < extra)
            for rank, k in enumerate(names)), "Incorrect P52 reserve or equal split")


def verify(panel, orders, matched, stats):
    """Reprice constant daily weights using index ratios through each prior close."""
    require(isinstance(panel, dict) and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL),
            "Invalid P52 basket")
    days = history_accounts.sessions()
    first = {}
    for i, day in enumerate(days):
        first.setdefault(day[:7], i)
    fills = {days[i] for i in first.values()}
    require(all(isinstance(x, dict) and x.keys() == fills for x in (orders, matched, stats)),
            "Incomplete P52 calendar")
    names = sorted(panel.keys() - {"BIL"})
    with localcontext(Context(prec=90, rounding=ROUND_HALF_EVEN)):
        gross = {}
        for name, rows in panel.items():
            require(isinstance(rows, list) and len(rows) == len(days) and all(
                isinstance(r, dict) and r.get("date") == d for r, d in zip(rows, days)
            ), "Invalid P52 session calendar")
            levels = [_amount(r.get("total_index"), computed=True) for r in rows]
            require(min(levels) > 0, "Invalid P52 index")
            gross[name] = [b / a for a, b in zip(levels, levels[1:])]

        for i in first.values():
            day = days[i]
            row, control, record = orders[day], matched[day], stats[day]
            require(all(isinstance(x, dict) and x.keys() == panel.keys() for x in (row, control))
                    and isinstance(record, dict) and record.keys() == {"state", "target", "unit"},
                    "Incomplete P52 inputs")
            ordered_weights(row)
            require(row["BIL"] == D(".2"), "Invalid P51 bill weight")
            state, reserve = "warmup", D(".2")
            target = unit = D(0)
            if i >= 127:
                portfolio = basket = D(0)
                # Ratio j ends at close j+1. Offset gains against losses before truncation.
                for j in range(i - 127, i - 1):
                    diffs = [gross[name][j] - gross["BIL"][j] for name in names]
                    portfolio += min(0, sum(row[k] * x for k, x in zip(names, diffs))) ** 2
                    basket += min(0, sum(diffs)) ** 2
                target = (portfolio / 126).sqrt()
                unit = (basket / 126).sqrt() / len(names)
                if not target:
                    state, reserve = "zero", D(1)
                elif portfolio * len(names)**2 > basket * D(".64"):
                    state = "capped"
                else:
                    state = "matched"
                    reserve = (1 - target / unit).quantize(D("1e-24"))
            require(record["state"] == state, f"Incorrect P52 match state on {day}")
            _risk(record["target"], target)
            _risk(record["unit"], unit)
            _allocation(control, names, reserve)


def verify_summary(matched, stats, summary):
    """Recompute scored exposure and daily errors as exact rational numbers."""
    from fractions import Fraction as F
    dates = sorted(day for day in matched if "2011" <= day[:4] <= "2025")
    reserves = [F(matched[d]["BIL"]) for d in dates]
    errors = []
    capped = 0
    for day, reserve in zip(dates, reserves, strict=True):
        target, unit = (F(stats[day][k]) for k in ("target", "unit"))
        capped += 5 * target > 4 * unit
        errors.append(10000 * abs(target - unit * (1 - reserve)))
    require(summary["total"] == len(dates) == 180 and summary["capped"] == capped,
            "Independent P52 month count mismatch")
    for field, expected in (("mean_bil", sum(reserves)/180), ("mean_gap_bp", sum(errors)/180),
                            ("worst_gap_bp", max(errors))):
        require(abs(F(summary[field]) - expected) <= F("1e-65"), "Independent P52 metric mismatch")
