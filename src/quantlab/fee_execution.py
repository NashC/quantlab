"""P43.1 bond trading cost sensitivity, including a frictionless reference."""

from quantlab import mix_execution
from quantlab.bond_omit import FUNDS
from quantlab.historian import require
from quantlab.resilience_execution import Engine

FEES = (0, 1, 5, 15, 30)


def evaluate(panel, orders, selected, fee):
    """Use the same preselected closes at each assumed total cost per dollar traded."""
    require(isinstance(panel, dict) and panel.keys() == {*FUNDS, "BIL"}, "Expected full P42 bond basket")
    require(type(fee) is int and fee in FEES, "Unexpected execution cost")
    require(isinstance(selected, (set, frozenset)), "Expected selected monthly fills")
    rows = Engine(panel, universe=panel.keys()).ledger(
        orders, fee, "monthly", selected=selected, allow_low_cost=True)
    require([r["date"] for r in rows if r["action"] != "hold"] == sorted(selected),
            "Selected execution dates changed")
    return mix_execution.summarize(rows, fee), rows
