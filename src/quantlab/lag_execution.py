"""P47.1 Shift preselected monthly decisions by trading sessions at a fixed 5 bp."""

from quantlab import mix_execution
from quantlab.bond_omit import FUNDS
from quantlab.explore_general import GROUPS
from quantlab.historian import require
from quantlab.resilience_execution import Engine

LAGS = (0, 1, 5)
BONDS = frozenset((*FUNDS, "BIL"))
GLOBAL = frozenset((*GROUPS["countries"].split(), *GROUPS["real_assets"].split(), "BIL"))


def evaluate(panel, orders, selected, lag):
    """Leave entry unchanged. Earn returns on the previous holdings up to each delayed close."""
    require(isinstance(panel, dict) and panel.keys() in (BONDS, GLOBAL), "Unexpected P47 basket")
    require(type(lag) is int and lag in LAGS, "Expected a 0, 1 or 5 session lag")
    require(isinstance(selected, (set, frozenset)), "Expected selected monthly fills")
    rows = Engine(panel, universe=panel.keys()).ledger(
        orders, 5, "monthly", selected=selected, selected_lag=lag)
    days = [row["date"] for row in panel["BIL"]]
    expected = [days[i + lag if i else 0] for i, day in enumerate(days) if day in selected]
    require([r["date"] for r in rows if r["action"] != "hold"] == expected,
            "Delayed execution dates changed")
    return mix_execution.summarize(rows, 5), rows
