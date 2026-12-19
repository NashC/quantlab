"""P32 reconstructs fixed P31 paths and decomposes differences in maximum loss."""

from decimal import Context, Decimal as D, localcontext

from quantlab import dynamic_walk, history_accounts, resilience_grid, resilience_match, resilience_study
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.resilience_execution import Engine
from quantlab.strategy_audit import _same

CONTROLS = ("spy_80", "bills_40", "equal")


def bridge(name, losses):
    """A signed, ordered comparison of distinct loss episodes, without causal claims."""
    with localcontext(Context(prec=70)):
        base = D(losses["spy_80"])
        diversified = D(losses["equal"]) if name.startswith("relative_") else base
        matched = D(losses["matched_" + name])
        actual = D(losses[name])
        parts = dict(diversification=base-diversified, allocation=diversified-matched,
                     timing=matched-actual)
        _same(sum(parts.values()), base-actual, "loss attribution")
        return {k: str(v) for k, v in dict(parts, total=base-actual).items()}


def evaluate(signals, panel, source, *, paths=None):
    from quantlab import downside_audit, downside_crises, downside_recovery, downside_sample

    days = history_accounts.sessions()
    engine = Engine(panel)
    grid = resilience_grid.orders(signals, dynamic_walk.sessions())
    fills = list(next(iter(grid.values())))
    returns, accounts, marks = {}, {}, {}

    def evaluate_path(name, orders, original):
        rows = engine.ledger(orders, 5, "monthly")
        summary = resilience_study._summary(rows, days, 5)
        require(all(original[k] == summary[k] for k in ("ledger_sha256", "ending_wealth_usd", "max_drawdown")),
                "Different prior path for " + name)
        recovery = downside_recovery.evaluate(rows, days)
        episode = recovery["deepest"]
        require(all(episode[k] == summary[k] for k in ("peak", "trough", "recovery")), "Different recovery episode")
        _same(episode["max_drawdown"], D(summary["max_drawdown"]), "drawdown")
        accounts[name] = dict(summary=summary, episodes=recovery, crises=downside_crises.evaluate(rows, days))
        marks[name] = [r["wealth_usd"] for r in rows]
        returns[name] = [D(r["net_return"]) for r in rows]
        return rows

    for key in CONTROLS:
        weights = {s: D(w) for s, w in dynamic_walk.controls()[key].items()}
        evaluate_path(key, dict.fromkeys(fills, weights), source["controls"][key])
    for key, orders in grid.items():
        original = source["accounts"][key]
        require(original["orders_sha256"] == digest(json_bytes(orders)), "P31 orders changed")
        rows = evaluate_path(key, orders, original["cases"]["monthly"])
        mean = resilience_match.exposure(rows)
        weights = {s: D(v) for s, v in original["matched_targets"].items()}
        rows = evaluate_path("matched_"+key, dict.fromkeys(fills, weights), original["cases"]["matched"])
        resilience_match.check(mean, rows)
    samples = downside_sample.evaluate(returns, days)
    require(samples.keys() == accounts.keys() and len(accounts) == 21, "Incomplete P32 sampling")
    for name, account in accounts.items():
        downside_audit.check(days, marks[name], account, samples[name])
    losses = {k: a["summary"]["max_drawdown"] for k, a in accounts.items()}
    attribution = {k: bridge(k, losses) for k in grid}
    if paths is not None:
        paths.update(returns)
    return dict(accounts=accounts, samples=samples, attribution=attribution,
                retrospective=True, prospective_approved=False, research_authorized=False)
