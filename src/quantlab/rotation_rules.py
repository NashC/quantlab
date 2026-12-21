"""P61.2 · Relative momentum and two controls with one equity budget."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
import re

from quantlab import rotation_dates
from quantlab.general_orders import SCALE
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount


def validate(spec):
    fields = {"schema", "symbols", "equities", "lookback", "frequency", "top_n", "equity_cap_pct", "fee_bp"}
    if type(spec) is dict and "allocation" in spec:
        fields.add("allocation")
        require(spec["allocation"] in ("equal", "inverse_volatility", "risk_parity", "minimum_variance"), "Unknown allocation")
    if type(spec) is dict and "defense" in spec:
        fields.add("defense")
        require(spec["defense"] in ("none", "trend", "volatility"), "Unknown defensive overlay")
        if spec["defense"] == "volatility":
            fields.add("target_pct")
            require(type(spec.get("target_pct")) is int and 1 <= spec["target_pct"] <= 50,
                    "Choose an annual volatility target of 1 to 50 percent")
    require(type(spec) is dict and spec.keys() in (fields, fields | {"start_year", "end_year"}), "Expected exact rotation settings")
    rotation_dates.years(spec)
    for field in ("symbols", "equities"):
        names = spec[field]
        require(type(names) is list and all(type(s) is str and re.fullmatch("[A-Z][A-Z0-9]{0,9}", s)
                                           for s in names) and names == sorted(set(names)),
                f"Expected sorted unique {field}")
    symbols = spec["symbols"]
    require(2 <= len(symbols) <= 11 and "BIL" not in symbols and set(spec["equities"]) <= set(symbols),
            "Expected two to eleven funds, BIL reserved, and a subset of equity funds")
    for key, options in (("schema", (1,)), ("lookback", (63, 126, 252)), ("top_n", range(1, len(symbols)+1)),
                         ("equity_cap_pct", range(101)), ("fee_bp", range(101))):
        require(type(spec[key]) is int and spec[key] in options, f"Invalid {key}")
    require(spec["frequency"] in ("monthly", "quarterly"), "Invalid rotation frequency")
    return dict(spec, symbols=symbols.copy(), equities=spec["equities"].copy())


def _weights(spec, selected):
    """Allocate in whole 1e-24 units. Only equity holdings can be reduced."""
    units = dict.fromkeys(spec["symbols"], 0)

    def split(budget, names):
        whole, extra = divmod(budget, len(names))
        for i, symbol in enumerate(sorted(names)):
            units[symbol] = whole + (i < extra)

    split(SCALE, selected)
    equities = set(selected).intersection(spec["equities"])
    cap = SCALE * spec["equity_cap_pct"] // 100
    if sum(units[s] for s in equities) > cap:
        split(cap, equities)
    units["BIL"] = SCALE - sum(units.values())
    with localcontext(Context(prec=50)):
        weights = {s: D(v)/SCALE for s, v in units.items()}
    ordered_weights(weights)
    return weights


def base_weights(panel, selected, index, spec):
    if spec.get("allocation", "equal") == "equal":
        return _weights(spec, selected)
    if spec["allocation"] == "minimum_variance":
        from quantlab.studio_rolling import weights
    else:
        from quantlab.rotation_allocation import weights
    return weights(panel, selected, index, spec)


def build(panel, spec):
    """Decide on the last completed close and fill at the next session close."""
    spec = validate(spec)
    symbols = spec["symbols"]
    days = rotation_dates.sessions(spec)
    require(type(panel) is dict and panel.keys() == {*symbols, "BIL"}, "Unexpected rotation panel")
    for rows in panel.values():
        require(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(r, dict) and r.get("date") == d for r, d in zip(rows, days)),
                "Incomplete rotation calendar")
    entry = rotation_dates.entry(spec)
    fixed = _weights(spec, symbols)
    rotation, resets = {}, {}
    for index, day in enumerate(days):
        if day < entry or days[index-1][:7] == day[:7]:
            continue
        if spec["frequency"] == "quarterly" and day[5:7] not in ("01", "04", "07", "10"):
            continue
        last = index - 1
        first = last - spec["lookback"]
        require(first >= 0, "Incomplete rotation warm-up")
        growth = {}
        for s in symbols:
            start, end = (_amount(panel[s][i].get("total_index"), computed=True) for i in (first, last))
            require(start > 0 and end > 0, "Expected positive total return indices")
            growth[s] = Fraction(end) / Fraction(start)
        # Exact ratios avoid rounding near ties. Never use the fill-day mark.
        ranked = sorted(symbols, key=lambda s: (-growth[s], s))
        selected = ranked[:spec["top_n"]]
        target = base_weights(panel, selected, index, spec)
        if spec.get("defense", "none") != "none":
            from quantlab import studio_defense
            target = studio_defense.apply(panel, target, index, spec)
        rotation[day] = target
        resets[day] = fixed.copy()
    return dict(strategy=rotation, monthly=resets, benchmark={min(rotation): fixed})


def sizing_note(spec):
    note = {"equal": "",
            "minimum_variance": " Refit long-only minimum variance each period using prior returns and 20% diagonal shrinkage.",
            "inverse_volatility": " Size selected funds by inverse volatility before applying the cap.",
            "risk_parity": " Equalize risk contributions before the cap using 20% covariance shrinkage toward the diagonal."
            }[spec.get("allocation", "equal")]

    if spec.get("defense") == "trend":
        note += " Hold BIL when the base basket finishes at or below its moving average."
    elif spec.get("defense") == "volatility":
        note += f" Reduce exposure toward {spec['target_pct']}% annual volatility without leverage. BIL holds the residual."
    return note
