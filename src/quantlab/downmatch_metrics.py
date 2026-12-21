"""P52.3 Monthly downside risk matching diagnostics after warmup."""
from decimal import Context, Decimal as D, InvalidOperation, localcontext

from quantlab import history_accounts, matched_bills
from quantlab.historian import require


def _risk(value):
    require(isinstance(value, str), "Expected decimal risk")
    try:
        risk = D(value)
    except InvalidOperation:
        raise ValueError("Invalid downside risk") from None
    require(risk.is_finite() and risk >= 0, "Invalid downside risk")
    return risk


def summarize(matched, stats):
    """Average monthly target BIL and absolute daily RMS gaps, including capped months."""
    with localcontext(Context(prec=80)):
        require(isinstance(matched, dict) and matched, "Missing targets")
        positions = {day: i for i, day in enumerate(history_accounts.sessions())}
        if all(isinstance(row, dict) and row.keys() == {"BIL"} for row in matched.values()):
            first = {}
            for d in positions:
                first.setdefault(d[:7], d)
            days = list(first.values())
            require(matched.keys() == set(days), "Unexpected reserve dates")
            names = None
        else:
            days, names = matched_bills.validate(matched)
        require(isinstance(stats, dict) and stats.keys() == matched.keys(), "Missing risk estimates")
        reserves, gaps = [], []
        capped = 0
        for day in days:
            row = stats[day]
            require(isinstance(row, dict) and {"state", "target", "unit"} <= row.keys(),
                    "Incomplete risk estimates")
            target, unit = _risk(row["target"]), _risk(row["unit"])
            reserve = matched[day]["BIL"]
            if names is None:
                require(isinstance(reserve, D) and reserve.is_finite() and D(".2") <= reserve <= 1
                        and reserve == reserve.quantize(D("1e-24")), "Invalid bill reserve")
            else:
                require(matched[day] == matched_bills.allocate(names, reserve), "Unequal risky basket")
            if positions[day] <= 126:
                require(target == unit == 0 and reserve == D(".2") and row["state"] == "warmup",
                        "Invalid warmup")
                continue
            gap = abs(target - unit * (1 - reserve))
            if target == 0:
                state, valid = "zero", reserve == 1
            elif target > D(".8") * unit:
                state, valid = "capped", reserve == D(".2")
            else:
                # At an exact half-unit only the even reserve is valid.
                state = "matched"
                valid = reserve == (1 - target / unit).quantize(D("1e-24"))
            require(valid and row["state"] == state, "Inconsistent risk match")
            if day >= "2011":
                reserves.append(reserve)
                gaps.append(gap * 10000)
                capped += state == "capped"
        total = len(gaps)
        require(total == 180, "Incomplete scoring months")
        return dict(total=total, capped=capped, mean_bil=str(sum(reserves) / total),
                    mean_gap_bp=str(sum(gaps) / total), worst_gap_bp=str(max(gaps)))
