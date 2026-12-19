"""P38.2 execute pooled targets once per fill and report post-warmup results."""

from decimal import Context, Decimal as D, localcontext

from quantlab import chrono_audit, chrono_metrics
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.resilience_execution import Engine
from quantlab.strategy_audit import _same

COMPONENTS = ("equal", "relative_126", "absolute", "volatility")
NAMES = (*COMPONENTS, "mix", *("omit_" + k for k in COMPONENTS))
CASES = {"monthly": (5, "monthly"), "cost15": (15, "monthly"), "delay": (5, "delay")}


def evaluate(panel, schedules):
    """Retain continuous holdings, including the first 2011 reset's actual trades."""
    require(isinstance(panel, dict) and len(panel) == 19 and "BIL" in panel,
            "Expected 18 risk funds and one shared BIL sleeve")
    require(isinstance(schedules, dict) and schedules.keys() == set(NAMES),
            "Expected all nine P38 schedules")
    return _execute(panel, schedules, NAMES)


def _execute(panel, schedules, names, *, cases=CASES):
    """Apply the same costs, timing and independent period checks to each portfolio."""
    engine = Engine(panel, universe=panel.keys())
    accounts, returns = {}, {}
    for name in names:
        accounts[name] = {}
        for case, (cost, mode) in cases.items():
            rows = engine.ledger(schedules[name], cost, mode)
            accounts[name][case] = summarize(rows, cost)
            if case == "monthly":
                returns[name] = [D(r["net_return"]) for r in rows if r["date"] >= "2011"]
            del rows
    return accounts, returns


def summarize(rows, cost):
    """Score the continuous account after warmup and reconcile trading charges."""
    periods = chrono_metrics.evaluate(rows)
    chrono_audit.periods(rows, periods)
    scored = [r for r in rows if r["date"] >= "2011"]
    with localcontext(Context(prec=80)):
        charges = sum(D(r["cost_usd"]) for r in scored)
        _same(charges, sum(D(r["traded_usd"]) for r in scored) * cost / 10000,
              "pooled execution costs")
        weights = [D(r["sleeves"]["BIL"]["weight"]) for r in scored]
        require(all(0 <= w <= 1 for w in weights), "Invalid closing BIL weight")
        mean = sum(weights) / len(weights)
    return dict(ledger_sha256=digest(json_bytes(rows)), periods=periods,
                cost_usd=str(charges), mean_bil=str(mean))
