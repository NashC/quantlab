"""P36.3 apply the P35 annual rule to a prespecified basket at five basis points."""

from decimal import Decimal

from quantlab import chrono_metrics, chrono_select, chrono_audit
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.resilience_execution import Engine


def evaluate(panel, schedules):
    require(isinstance(panel, dict) and len(panel) == 10 and "BIL" in panel,
            "Expected nine risk funds and BIL")
    fixed = (*chrono_select.CANDIDATES, "blend", "equal")
    require(isinstance(schedules, dict) and schedules.keys() == set(fixed),
            "Expected five P36 schedules")
    engine = Engine(panel, universe=panel.keys())
    accounts, ledgers, balances = {}, {}, {}

    def run(name, orders):
        require(isinstance(orders, dict) and all(isinstance(w, dict) and w.get("BIL") == Decimal(".2")
                                                 for w in orders.values()), "Expected 20% BIL")
        rows = engine.ledger(orders, 5, "monthly")
        accounts[name] = dict(ledger_sha256=digest(json_bytes(rows)), periods=chrono_metrics.evaluate(rows))
        chrono_audit.periods(rows, accounts[name]["periods"])
        if name == "adaptive":
            chrono_audit.verify(panel,schedules,balances,choices,rows,"monthly")
        if name in chrono_select.CANDIDATES:
            balances[name] = {int(r["date"][:4]):float(r["wealth_usd"]) for r in rows}
            ledgers[name] = [dict(date=r["date"], net_return=r["net_return"]) for r in rows]

    for name in fixed:
        run(name, schedules[name])
    choices = chrono_select.choose(ledgers)
    selected = {c["year"]: c["winner"] for c in choices}
    require(list(selected) == list(range(2011, 2026)) and len(choices) == 15
            and all(c["through"] < str(c["year"]) and c["winner"] in chrono_select.CANDIDATES
                    for c in choices), "Invalid P36 choice sequence")
    # Execute one continuous account, including each January's actual switch costs.
    adaptive = {day: schedules["blend" if day < "2011" else selected[int(day[:4])]][day]
                for day in schedules["blend"]}
    run("adaptive", adaptive)
    return dict(accounts=accounts, choices=choices, orders_sha256=digest(json_bytes(adaptive)))
