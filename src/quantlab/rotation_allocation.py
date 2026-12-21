"""P64 · Size selected funds using only completed return intervals."""

from decimal import Context, Decimal as D, localcontext

from quantlab import multi_weights
from quantlab.general_orders import SCALE
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount


def _fit(panel, names, index, n, method):
    # P27 uses a fixed 252-row matrix. Keep its centering, shrinkage and
    # risk-budget solver while allowing the rotation window to vary.
    columns = []
    for name in names:
        levels = [_amount(r.get("total_index"), computed=True)
                  for r in panel[name][index-n-1:index]]
        require(len(levels) == n+1 and min(levels) > 0, "Incomplete sizing window")
        ratios = [b/a for a, b in zip(levels, levels[1:])]
        offsets = [r-ratios[0] for r in ratios]
        mean = sum(offsets)/n
        columns.append([v-mean for v in offsets])
    cov = [[multi_weights._dot(a, b)/(n-1) * (1 if i == j else 1-multi_weights.SHRINKAGE)
            for j, b in enumerate(columns)] for i, a in enumerate(columns)]
    sigma = [row[i].sqrt() for i, row in enumerate(cov)]
    require(min(sigma) > 0, "Zero variance in selected ETF history")
    if method == "inverse_volatility":
        relative = [1/sd for sd in sigma]
    else:
        relative = multi_weights._parity(cov, sigma)
    total = sum(relative)
    units = _split(dict(zip(names, relative, strict=True)), SCALE)
    target = [D(units[name])/SCALE for name in names]
    require(min(target) > 0 and total > 0, "Insufficient precision for ETF sizing")
    if method == "risk_parity":
        effects = [v * multi_weights._dot(row, target) for v, row in zip(target, cov, strict=True)]
    else:
        effects = [v * sd for v, sd in zip(target, sigma, strict=True)]
    budget = sum(effects)
    require(budget > 0 and all(abs(e/budget - D(1)/len(names)) <= D("1e-10") for e in effects),
            "Rounded ETF weights fail the fitted risk budget")
    return units


def _split(relative, budget):
    """Largest remainders with alphabetical tie breaks preserve the exact budget."""
    total = sum(relative.values())
    require(total > 0 and min(relative.values()) > 0, "Invalid sizing ratios")
    exact = {k: D(budget)*v/total for k, v in relative.items()}
    units = {k: int(v) for k, v in exact.items()}
    order = sorted(units, key=lambda k: (units[k]-exact[k], k))
    for k in order[:budget-sum(units.values())]:
        units[k] += 1
    require(sum(units.values()) == budget, "Invalid rounded sizing budget")
    return units


def weights(panel, selected, index, spec):
    """Compute unconstrained risk budgets first. Equity caps can change risk shares."""
    method, n, cap = spec["allocation"], spec["lookback"], spec["equity_cap_pct"]
    names = sorted(selected)
    require(method in ("inverse_volatility", "risk_parity") and type(n) is int
            and n in (63, 126, 252) and type(index) is int and index > n
            and type(cap) is int and 0 <= cap <= 100, "Invalid rotation sizing settings")
    require(panel.keys() == {*spec["symbols"], "BIL"} and len(set(names)) == len(names) == spec["top_n"]
            and names and set(names) <= set(spec["symbols"]) and "BIL" not in names
            and all(index < len(panel[s]) for s in names), "Invalid ETF selection")
    with localcontext(Context(prec=80)):
        units = _fit(panel, names, index, n, method)
        equity = {s:v for s,v in units.items() if s in spec["equities"]}
        limit = SCALE * cap // 100
        if sum(equity.values()) > limit:
            units.update(_split(equity, limit))
        units["BIL"] = SCALE - sum(units.values())
        result = {name: D(units.get(name, 0))/SCALE for name in sorted(panel)}
        ordered_weights(result)
        return result
