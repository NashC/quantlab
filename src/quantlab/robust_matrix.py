"""P20 matched controls and predeclared one-at-a-time sensitivity checks."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F
from itertools import groupby, pairwise

from quantlab import robust_cases, robust_controls, strategy_account, strategy_audit, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

# Stress windows are historical examples chosen after seeing these periods.
STRESS = (("2020-02-19", "2020-03-23"), ("2021-12-31", "2022-12-30"))
CONTROLS = {
    "passive": ("Buy and hold", "Start at 80% SPY and allow the holdings to drift."),
    "monthly": ("Monthly 80/20", "Reset to 80% SPY at every monthly fill."),
    "matched": ("Matched exposure", "Fit one monthly weight to the full sample’s mean exposure. Retrospective only."),
    "lagged": ("Prior-year exposure", "Reset monthly using the previous year’s mean SPY exposure. Start at 80%."),
}


def _labels(key, case):
    if key in CONTROLS:
        return CONTROLS[key]
    period = case["lookback"]
    if key in ("short", "medium", "long"):
        return f"{period} sessions", f"Estimate from {period} trailing daily returns, keeping monthly trades."
    return {
        "base": ("Original rule", f"Use {period} returns at each month end and fill at the next close."),
        "quarterly": ("Quarterly", "Use quarter-end signals with a fill at the next close."),
        "delay": ("Delayed fills", "Shift every trade after entry one session later."),
        "cost": ("Higher costs", "Add 10 bp of slippage per dollar traded, including entry."),
        "combined": ("Delay and costs", "Delay post-entry fills by one session and add 10 bp of slippage."),
    }[key]


def _check_orders(spy, settings, rule, targets):
    # Independent of scenario construction. Use raw ex-date factors and
    # adjacent calendar months, never the strategy's computed index levels.
    factors = [F(b["split"]) * (F(b["close"]) + F(b["cash"])) / F(a["close"])
               for a, b in pairwise(spy)]
    expected = {}
    for i, (a, b) in enumerate(pairwise(spy)):
        day = b["date"]
        if day[:4] < "2017" or a["date"][:7] == day[:7]:
            continue
        if settings["frequency"] == "quarterly" and day[5:7] not in ("01", "04", "07", "10"):
            continue
        first = i - settings["lookback"]
        fill = i + 1 + (settings["delay"] if expected else 0)
        require(first >= 0 and fill < len(spy), "Unavailable signal or execution date")
        expected[spy[fill]["date"]] = strategy_audit._estimate(rule, factors[first:i])[1]
    require(expected == targets, "Scenario differs from independent signal or fill calculation")


def _check_fills(rows, weights, settings):
    """Tie actual marks to the requested orders and separate commission from slippage."""
    require([r["date"] for r in rows if r["action"] != "hold"] == sorted(weights),
            "Ledger fills differ from the requested dates")
    for i, row in enumerate(rows):
        day = row["date"]
        if day in weights:
            require(row["action"] == ("rebalance" if i else "entry"), "Unexpected strategy trade")
            strategy_audit._same(row["sleeves"]["SPY"]["weight"], weights[day], "executed exposure")
        else:
            require(not D(row["traded_usd"]), "Turnover outside a fill")
        traded = D(row["traded_usd"])
        strategy_audit._same(row["fees_usd"], traded * D(settings["fee_bp"]) / 10000, "commission")
        strategy_audit._same(row["slippage_usd"], traded * D(settings["slippage_bp"]) / 10000, "slippage")


def _check_pairs(results, dates):
    """The delayed path must use the old signals. Costs cannot change order dates or weights."""
    rows = {r["key"]: r for r in results}
    base = rows["base"]["targets"]
    following = dict(pairwise(dates))
    shifted = {day if day == dates[0] else following[day]: weight for day, weight in base.items()}
    require(rows["delay"]["targets"] == shifted, "Delay changed the source signals")
    quarterly = {day: value for day, value in base.items() if day[5:7] in ("01", "04", "07", "10")}
    require(rows["quarterly"]["targets"] == quarterly, "Quarterly signals differ from month ends")
    for original, stressed in (("base", "cost"), ("delay", "combined")):
        left, right = rows[original], rows[stressed]
        require(left["targets"] == right["targets"], "Costs changed the signal path")
        require(D(right["summary"]["ending_wealth_usd"]) < D(left["summary"]["ending_wealth_usd"]),
                "Higher execution costs failed to reduce identical-trade wealth")
        # Proportional costs scale post-trade balances, leaving interval weights unchanged.
        for a, b in zip([left["summary"], *left["folds"], *left["stress"]],
                        [right["summary"], *right["folds"], *right["stress"]], strict=True):
            strategy_audit._same(b["mean_spy_weight"], D(a["mean_spy_weight"]), "cost-only exposure")


def _measure(rows, previous, cost):
    with localcontext(Context(prec=50)):
        metrics = strategy_walk._summary(rows, previous)
    strategy_audit._scope(rows, previous, metrics, cost_bp=cost)
    return metrics


def _row(key, settings, targets, rows):
    """Annual returns include first-day trades. Stress starts after the anchor close."""
    label, description = _labels(key, settings)
    cost = D(settings["fee_bp"]) + D(settings["slippage_bp"])
    positions = {row["date"]: i for i, row in enumerate(rows)}
    summary = _measure(rows, None, cost)
    folds, stress = [], []
    previous = None
    cumulative = D(1)
    for _, group in groupby(rows, lambda r: r["date"][:4]):
        part = list(group)
        fold = _measure(part, previous, cost)
        folds.append(fold)
        cumulative *= 1 + D(fold["total_return"])
        previous = part[-1]
    strategy_audit._same(summary["total_return"], cumulative - 1, "annual compounding")
    for first, last in STRESS:
        require(first in positions and last in positions, "Incomplete stress dates")
        lo, hi = positions[first], positions[last]
        stress.append(dict(_measure(rows[lo + 1:hi + 1], rows[lo], cost), start=first))
    return dict(key=key, label=label, description=description, summary=summary, folds=folds, stress=stress,
                targets={day: str(value) for day, value in targets.items()}, ledger_sha256=digest(json_bytes(rows)))


def compare(panel, reference, scenarios):
    """Reconcile every row or withhold the entire comparison."""
    rule = reference["rule"]
    require(json_bytes(scenarios) == json_bytes(robust_cases.cases(rule)), "Scenario settings changed")
    with localcontext(Context(prec=80)):
        original = reference["ledgers"]["strategy"]
        dates = [r["date"] for r in original]
        defaults = scenarios["base"]
        monthly = {d["fill_date"]: D(".8") for d in reference["decisions"]}
        controls = {"passive": {dates[0]: D(".8")}, "monthly": monthly,
                    **robust_controls.controls(panel, original)}
        result = []
        # JSON receipt serialization sorts keys. Use explicit scenario order on every replay.
        for key in ("base", *CONTROLS, *(k for k in robust_cases.cases(rule) if k != "base")):
            settings = scenarios.get(key, defaults)
            if key in controls:
                weights = controls[key]
            else:
                weights = robust_cases.targets(panel, rule, settings)
                _check_orders(panel["SPY"], settings, rule, weights)
            rows = strategy_account.ledger(panel, weights, fee_bp=settings["fee_bp"],
                                           slippage_bp=settings["slippage_bp"])
            require([r["date"] for r in rows] == dates, "Unmatched scenario sessions")
            _check_fills(rows, weights, settings)
            row = _row(key, settings, weights, rows)
            if key in ("base", "passive"):
                account = "strategy" if key == "base" else "benchmark"
                require(row["ledger_sha256"] == digest(json_bytes(reference["ledgers"][account]))
                        and row["summary"] == reference["summary"][account]
                        and row["folds"] == [f[account] for f in reference["folds"]],
                        "Baseline differs from the original trial")
            if key in ("matched", "lagged"):
                require(weights.keys() == monthly.keys(), "Control dates differ")
                if key == "matched":
                    difference = D(row["summary"]["mean_spy_weight"]) - D(result[0]["summary"]["mean_spy_weight"])
                    require(len(set(weights.values())) == 1 and abs(difference) <= D("1e-9"),
                            "Exposure match failed")
                else:
                    prior = {int(f["start"][:4]) + 1: D(f["mean_spy_weight"]) for f in result[0]["folds"]}
                    for day, weight in weights.items():
                        strategy_audit._same(weight, prior.get(int(day[:4]), D(".8")), "lagged exposure")
            result.append(row)
        _check_pairs(result, dates)
    return dict(rows=result)
