"""P34.2 execute all monthly targets under common cost and delay assumptions."""

from quantlab import history_accounts, resilience_study
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.resilience_execution import Engine

CONTROLS = ("equal", "relative_105", "relative_126", "relative_147")
ACCOUNTS = (*CONTROLS, "blend", "omit_105", "omit_126", "omit_147")
CASES = {"monthly": (5, "monthly"), "cost15": (15, "monthly"), "delay": (5, "delay")}


def evaluate(panel, schedules, prior):
    """Reproduce four P32 accounts before evaluating any new blend or sensitivity."""
    require(isinstance(schedules, dict) and schedules.keys() == set(ACCOUNTS), "Incomplete P34 schedules")
    require(isinstance(prior, dict) and all(isinstance(prior.get(k), dict)
            and isinstance(prior[k].get("summary"), dict) and "ledger_sha256" in prior[k]["summary"]
            for k in CONTROLS), "Missing P32 control")
    days = history_accounts.sessions()
    engine = Engine(panel)
    results = {name: {} for name in ACCOUNTS}
    for case, (cost, mode) in CASES.items():
        for name in ACCOUNTS:
            # Trade the net target once. Averaging separately charged ledgers would
            # charge both sides of transfers internal to the blend.
            rows = engine.ledger(schedules[name], cost, mode)
            summary = resilience_study._summary(rows, days, cost)
            if case == "monthly" and name in CONTROLS:
                require(json_bytes(summary) == json_bytes(prior[name]["summary"]),
                        "Different P32 control for " + name)
            results[name][case] = summary
    return results
