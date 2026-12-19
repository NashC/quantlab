"""P31 frozen robustness matrix. No ranking or adaptive selection."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab import allocation_stats, dynamic_walk, history_accounts, history_metrics, resilience_match
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.strategy_audit import _same

SCENARIOS = {"monthly": (5, "monthly"), "cost15": (15, "monthly"), "cost30": (30, "monthly"),
             "delay": (5, "delay"), "quarterly": (5, "quarterly")}
PRIMARY = ("trend_126", "volatility_63", "relative_126")


def design():
    from quantlab.resilience_grid import GRID
    return {f"{rule}_{n}": "equal" if rule == "relative" else "bills_40"
            for rule, periods in GRID.items() for n in periods}


def _summary(rows, days, cost):
    require([r["date"] for r in rows] == days, "Incomplete execution path")
    with localcontext(Context(prec=80)):
        wealth = D(rows[-1]["wealth_usd"])
        growth = prod(1 + D(r["net_return"]) for r in rows)
        _same(wealth, D(10000)*growth, "linked net wealth")
        charges = sum(D(r["cost_usd"]) for r in rows)
        _same(charges, sum(D(r["traded_usd"]) for r in rows)*cost/10000, "execution cost")
        risk = allocation_stats._risk(
            [date.fromisoformat(day) for day in days], rows)
        a = dict(ledger_sha256=digest(json_bytes(rows)), ending_wealth_usd=str(wealth),
                 total_return=str(wealth/10000-1), max_drawdown=str(max(D(r["drawdown"]) for r in rows)),
                 cost_usd=str(charges), turnover=str(sum(D(r["turnover"]) for r in rows)), **risk)
        history_metrics.audit_summary(rows, a)
        return a


def evaluate(signals, panel, source):
    from quantlab import resilience_grid, resilience_stats
    from quantlab.resilience_execution import Engine

    days = history_accounts.sessions()
    grid = resilience_grid.orders(signals, dynamic_walk.sessions())
    benchmarks = design()
    require(grid.keys() == benchmarks.keys() and len(grid) == 9, "Missing P31 rules")
    fills = [r["fill_date"] for r in source["decisions"]]
    for name in PRIMARY:
        original = {r["fill_date"]: {s: D(w) for s, w in r["choices"][name]["weights"].items()}
                    for r in source["decisions"]}
        require(grid[name] == original, "P30 decision mismatch")
    engine = Engine(panel)
    results, returns, controls = {}, {}, {}

    def run(orders, cost, mode, prior=None):
        rows = engine.ledger(orders, cost, mode)
        summary = _summary(rows, days, cost)
        if prior is not None:
            old = source["cases"][0 if cost == 5 else 1]["accounts"][prior]
            require(old["ledger_sha256"] == summary["ledger_sha256"], "P30 account mismatch for " + prior)
        return rows, summary

    for name in sorted(set(benchmarks.values())):
        fixed = {s: D(w) for s, w in dynamic_walk.controls()[name].items()}
        rows, controls[name] = run(dict.fromkeys(fills, fixed), 5, "monthly", name)
        returns[name] = [D(r["net_return"]) for r in rows]
    for name, orders in grid.items():
        cases = {}
        for scenario, (cost, mode) in SCENARIOS.items():
            prior = name if name in PRIMARY and scenario in ("monthly", "cost15") else None
            rows, cases[scenario] = run(orders, cost, mode, prior)
            if scenario == "monthly":
                returns[name] = [D(r["net_return"]) for r in rows]
                goal = resilience_match.exposure(rows)
        weights = resilience_match.match(panel, days, goal)
        rows, cases["matched"] = run(dict.fromkeys(fills, weights), 5, "monthly")
        error = resilience_match.check(goal, rows)
        results[name] = dict(cases=cases, benchmark=benchmarks[name], mean_weights=goal, matched_targets=weights,
                             max_exposure_error=error, orders_sha256=digest(json_bytes(orders)))
    # Verify the daily paths used for inference against the reported terminal wealth.
    with localcontext(Context(prec=70)):
        for name, path in returns.items():
            row = controls[name] if name in controls else results[name]["cases"]["monthly"]
            _same(row["ending_wealth_usd"], D(10000)*prod(1+r for r in path), "paired path")
    statistics = resilience_stats.evaluate(returns, days, benchmarks)
    require(statistics.keys() == results.keys(), "Incomplete statistical family")
    return dict(accounts=results, controls=controls, statistics=statistics, retrospective=True,
                prospective_approved=False, research_authorized=False)
