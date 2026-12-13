"""Run and cross-check the fixed synthetic comparison before publishing any view."""

from decimal import Decimal as D
from math import fsum, isclose
from pathlib import Path

from quantlab.codec import json_bytes
from quantlab.crisis import crisis_scenarios
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.execution import execute
from quantlab.walk_forward import walk_forward

CASH = D(100000)
PASSIVE = dict(SPY=D(".8"), IEF=D(0), BIL=D(".2"))


def _costs(commission, slippage, spy, ief, bil):
    return dict(commission_bps=D(commission), slippage_bps=D(slippage),
                half_spread_bps=dict(SPY=D(spy), IEF=D(ief), BIL=D(bil)))


COSTS = {
    "free": _costs(0, 0, 0, 0, 0),
    "base": _costs("0.2", 1, "0.5", 1, "0.5"),
    "wide": _costs(1, 5, 3, 6, 2),
}


def _verify(returns, targets, delay, costs, result):
    """Independent floating point unit ledger. Solve fees by fixed point iteration."""
    assets = tuple(PASSIVE)
    rates = {s: float(costs["commission_bps"] + costs["slippage_bps"]
                      + costs["half_spread_bps"][s]) * .0001 for s in assets}
    prices = dict.fromkeys(assets, 1.)
    units = dict.fromkeys(assets, 0.)
    peak = float(CASH)
    max_error = paid = worst = turnover = 0.
    if len(result.ledger) != len(returns) + 1:
        raise ValueError("Stress ledger does not cover every close")
    for i, mark in enumerate(result.ledger):
        if i:
            for s in assets:
                prices[s] *= 1 + float(returns[i - 1][s])
        before = {s: units[s] * prices[s] for s in assets}
        gross = fsum(before.values()) if i else float(CASH)
        order = 0 if i == 0 else (i - delay if i > delay else None)
        target = targets.get(order)
        fee = 0.
        if target is not None:
            # The largest dashboard fee rate is 0.0012, a strict contraction.
            for _ in range(10):
                fee = fsum(abs((gross - fee) * float(target[s]) - before[s]) * rates[s]
                           for s in assets)
            units = {s: (gross - fee) * float(target[s]) / prices[s] for s in assets}
        traded = fsum(abs(units[s] * prices[s] - before[s]) for s in assets)
        turnover += traded / gross
        paid += fee
        value = fsum(units[s] * prices[s] for s in assets)
        peak = max(value, peak)
        worst = min(worst, value / peak - 1)
        error = abs(value - float(mark.wealth))
        max_error = max(max_error, error)
        if (mark.decision != (order if target is not None else None) or mark.index != i
                or error >= 1e-6 or abs(fee - float(mark.fees)) > 1e-6
                or abs(traded - float(mark.traded)) > 1e-6
                or not isclose(value / peak - 1, float(mark.drawdown), abs_tol=1e-10, rel_tol=0)):
            raise ValueError(f"Independent stress replay diverged at close {i}")
    if (result.unfilled or not isclose(paid, float(result.fees), abs_tol=1e-6, rel_tol=0)
            or not isclose(turnover, float(result.turnover), abs_tol=1e-10, rel_tol=0)
            or not isclose(worst, float(result.max_drawdown), abs_tol=1e-10, rel_tol=0)):
        raise ValueError("Stress totals or outstanding orders failed independent replay")
    return max_error


def _summary(result):
    ledger = result.ledger
    trough = min(range(len(ledger)), key=lambda i: ledger[i].drawdown)
    peak = max(CASH, *(m.wealth for m in ledger[:trough + 1]))
    recovery = next((m.index for m in ledger[trough+1:] if m.wealth >= peak), None)
    return dict(
        wealth=[float(m.wealth) for m in ledger], loss=float(result.max_drawdown),
        trough=trough if result.max_drawdown else None, recovery=recovery if result.max_drawdown else None,
        turnover=float(result.turnover), entry=float(ledger[0].fees), paid=float(result.fees),
        commission=float(result.commission), spread=float(result.spread), slippage=float(result.slippage),
        fills=[m.index for m in ledger if m.decision is not None], unfilled=result.unfilled,
    )


def stress_data():
    data = synthetic_dataset()
    plan = walk_forward(data)
    mandates = dict(parity=plan.targets, minimum=plan.minimum_targets, equal=plan.equal_targets,
                    passive=dict.fromkeys(plan.targets, PASSIVE))
    paths = {}
    marks = 0
    largest_error = 0.

    def run(key, returns, targets):
        nonlocal marks, largest_error
        for profile, costs in COSTS.items():
            for delay in (0, 2):
                result = execute(returns, targets, delay=delay, starting_cash=CASH, **costs)
                error = _verify(returns, targets, delay, costs, result)
                marks += len(result.ledger)
                largest_error = max(largest_error, error)
                paths[f"{key}/{profile}/{delay}"] = _summary(result)

    scenarios = {}
    for case in crisis_scenarios():
        scenarios[case.key] = dict(title=case.title, description=case.description, phases=case.phases)
        for method, schedule in mandates.items():
            final = schedule[max(schedule)]
            for step in (0, 21, 63):
                indices = range(0, len(case.returns), step) if step else (0,)
                run(f"{case.key}/{step}/{method}", case.returns, dict.fromkeys(indices, final))
    for method, schedule in mandates.items():
        run(f"walk/63/{method}", plan.returns, schedule)
    return dict(
        synthetic=True, snapshot=data.manifest.snapshot_sha256, cash=CASH, paths=paths,
        scenarios=scenarios, costs=COSTS, dates=plan.sessions, folds=plan.folds, stability=plan.stability,
        weights={k: [schedule[f.start] for f in plan.folds] for k, schedule in mandates.items()},
        checks=dict(paths=len(paths), marks=marks, max_wealth_error_usd=largest_error),
    )


def render_stress() -> str:
    assets = Path(__file__).parent

    def read(name):
        return (assets / name).read_text(encoding="utf-8")

    styles = "\n".join(read(name) for name in ("style.css", "lab.css", "stress.css"))
    data = json_bytes(stress_data()).decode().replace("<", r"\u003c")
    return (read("stress.html").replace("/*STYLE*/", styles)
            .replace("/*APP*/", read("stress.js")).replace("/*DATA*/", data))
