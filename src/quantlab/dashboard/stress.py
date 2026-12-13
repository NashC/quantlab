"""Run and cross-check the fixed synthetic comparison before publishing any view."""

from math import fsum, isclose
from pathlib import Path

from quantlab.attribution import contributions
from quantlab.codec import json_bytes
from quantlab.crisis import crisis_scenarios
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.execution import execute, holding_periods
from quantlab.stress_settings import CASH, COSTS, PASSIVE
from quantlab.walk_confidence import walk_confidence
from quantlab.walk_forward import walk_forward
from quantlab.walk_refit import refit_grid


def _matches(expected, actual, tol=1e-6):
    # Absolute tolerances only. A NaN must fail, even for a zero-cost path.
    return actual.is_finite() and isclose(expected, float(actual), abs_tol=tol, rel_tol=0)


def _verify(returns, targets, delay, costs, result):
    """Independent floating point unit ledger. Solve fees by fixed point iteration."""
    assets = tuple(PASSIVE)
    commission = float(costs["commission_bps"]) / 10000
    slippage = float(costs["slippage_bps"]) / 10000
    spreads = {s: float(costs["half_spread_bps"][s]) / 10000 for s in assets}
    rates = {s: commission + slippage + spreads[s] for s in assets}
    prices = dict.fromkeys(assets, 1.)
    units = dict.fromkeys(assets, 0.)
    peak = float(CASH)
    max_error = paid = worst = turnover = volume = spread_paid = 0.
    bases = []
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
            bases.append(gross)
            # The largest dashboard fee rate is 0.0012, a strict contraction.
            for _ in range(10):
                fee = fsum(abs((gross - fee) * float(target[s]) - before[s]) * rates[s]
                           for s in assets)
            units = {s: (gross - fee) * float(target[s]) / prices[s] for s in assets}
        trades = {s: units[s] * prices[s] - before[s] for s in assets}
        traded = fsum(map(abs, trades.values()))
        spread = fsum(spreads[s] * abs(trades[s]) for s in assets)
        spread_paid += spread
        volume += traded
        turnover += traded / gross
        paid += fee
        value = fsum(units[s] * prices[s] for s in assets)
        peak = max(value, peak)
        worst = min(worst, value / peak - 1)
        if (mark.decision != (order if target is not None else None) or mark.index != i
                or not _matches(value, mark.wealth) or not _matches(fee, mark.fees)
                or not _matches(traded, mark.traded) or not _matches(spread, mark.spread)
                or not _matches(commission * traded, mark.commission)
                or not _matches(slippage * traded, mark.slippage)
                or not _matches(traded / gross, mark.turnover, 1e-10)
                or not _matches(value / peak - 1, mark.drawdown, 1e-10)
                or any(not _matches(trades[s], mark.trades[s])
                       or not _matches(before[s], mark.marked[s])
                       or not _matches(units[s] * prices[s], mark.holdings[s]) for s in assets)):
            raise ValueError(f"Independent stress replay diverged at close {i}")
        max_error = max(max_error, abs(value - float(mark.wealth)))
    if (result.unfilled or result.starting_cash != CASH or not _matches(value, result.ending_wealth)
            or not _matches(paid, result.fees) or not _matches(volume, result.traded)
            or not _matches(spread_paid, result.spread) or not _matches(volume * commission, result.commission)
            or not _matches(volume * slippage, result.slippage)
            or not _matches(turnover, result.turnover, 1e-10)
            or not _matches(worst, result.max_drawdown, 1e-10)):
        raise ValueError("Stress totals or outstanding orders failed independent replay")
    for start, stop, period in zip(bases, bases[1:] + [value], holding_periods(result), strict=True):
        if not _matches(stop / start - 1, period.net_return, 1e-10):
            raise ValueError("Holding period failed independent replay")
    return max_error


def _summary(result):
    ledger = result.ledger
    trough = min(range(len(ledger)), key=lambda i: ledger[i].drawdown)
    high = max(result.starting_cash, *(m.wealth for m in ledger[:trough + 1]))
    # Use the last equal high. A pre-fee cash peak has no chart index.
    peak = next((i for i in range(trough, -1, -1) if ledger[i].wealth == high), None)
    recovery = next((m.index for m in ledger[trough+1:] if m.wealth >= high), None)
    return dict(
        wealth=[float(m.wealth) for m in ledger], loss=float(result.max_drawdown),
        trough=trough if result.max_drawdown else None, recovery=recovery if result.max_drawdown else None,
        peak=peak if result.max_drawdown else None,
        periods=[dict(scheduled=p.scheduled, filled=p.filled, through=p.through, traded=float(p.traded),
                      fees=float(p.fees), gain=float(p.net_return)) for p in holding_periods(result)],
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
    walks = {}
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
                walk = key.startswith("walk/")
                if walk:
                    walks.setdefault(f"{profile}/{delay}", {})[key.split("/")[-1]] = result
                paths[f"{key}/{profile}/{delay}"] = dict(
                    _summary(result), attribution=contributions(returns, result, periods=walk),
                )

    scenarios = {}
    for case in (*crisis_scenarios(), *crisis_scenarios(front_loaded=True)):
        key = case.key + ("_fast" if case.front_loaded else "")
        scenarios[case.key] = dict(title=case.title, description=case.description, phases=case.phases)
        for method, schedule in mandates.items():
            final = schedule[max(schedule)]
            for step in (0, 21, 63):
                indices = range(0, len(case.returns), step) if step else (0,)
                run(f"{key}/{step}/{method}", case.returns, dict.fromkeys(indices, final))
    for method, schedule in mandates.items():
        run(f"walk/63/{method}", plan.returns, schedule)
    confidence = {}
    for settings, group in walks.items():
        variants = {m: group[m] for m in ("parity", "minimum")}
        for control in ("equal", "passive"):
            confidence[f"{control}/{settings}"] = walk_confidence(
                plan.sessions, group[control], variants, sensitivity_blocks=(5, 42),
            )
    refits = refit_grid(data, plan)
    for setting, report in refits.items():
        group = walks[setting]
        for method, trial in report["trials"].items():
            for control, row in trial["benchmarks"].items():
                a, b = group[method], group[control]
                daily = confidence[f"{control}/{setting}"]["trials"][method]["mean_daily_excess"]
                if (not _matches(row["observed_net_return_gap"], (a.ending_wealth-b.ending_wealth)/CASH, 1e-12)
                        or not _matches(row["observed_drawdown_cushion"], a.max_drawdown-b.max_drawdown, 1e-12)
                        or not isclose(row["observed_mean_daily_excess"], daily, abs_tol=1e-12, rel_tol=0)):
                    raise ValueError("Refit baseline differs from the selected walk-forward pair")
    return dict(
        synthetic=True, snapshot=data.manifest.snapshot_sha256, cash=CASH, paths=paths, refits=refits,
        scenarios=scenarios, costs=COSTS, dates=plan.sessions, folds=plan.folds, confidence=confidence,
        stability=dict(parity=plan.stability, minimum=plan.minimum_stability),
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
