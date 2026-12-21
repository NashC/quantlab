"""P53.1 Fixed monthly bill reserves for the two P52 baskets."""
from decimal import Decimal

from quantlab import dynamic_walk, history_accounts, lag_execution, matched_bills
from quantlab.historian import require

RESERVES = ("20", "30", "40", "50", "60")


def build(panel):
    """Set targets using only the instrument list and trading calendar."""
    require(isinstance(panel, dict) and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL),
            "Unexpected P53 basket")
    days = history_accounts.sessions()
    for rows in panel.values():
        require(isinstance(rows, list) and len(rows) == len(days) and all(
            isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days)
        ), "Unexpected P53 calendar")

    fills = [slot["fill_date"] for slot in dynamic_walk.schedule(dynamic_walk.sessions())]
    grid = {}
    for percent in RESERVES:
        target = matched_bills.allocate(panel.keys() - {"BIL"}, Decimal(percent) / 100)
        grid[percent] = {day: target.copy() for day in fills}
    return grid
