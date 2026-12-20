"""P41.2 execute a subset of monthly resets with the P40 account convention."""

from quantlab import mix_execution
from quantlab.historian import require
from quantlab.resilience_execution import Engine


def evaluate(panel, orders, selected, fee, *, omission=False):
    """Retain every daily mark while applying trades only on the selected closes."""
    require(isinstance(panel, dict) and len(panel) in ((9,) if omission else (10, 19)) and "BIL" in panel,
            "Expected nine or eighteen funds plus BIL")
    require(isinstance(selected, (set, frozenset)), "Expected selected monthly fills")
    engine = Engine(panel, universe=panel.keys())
    rows = engine.ledger(orders, fee, "monthly", selected=selected)
    require([row["date"] for row in rows if row["action"] != "hold"] == sorted(selected),
            "Selected execution dates changed")
    return mix_execution.summarize(rows, fee), rows
