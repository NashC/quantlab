"""P42.1 Rebuild all four bond sleeves after excluding a single risky fund."""

from quantlab import explore_matched
from quantlab.historian import require

FUNDS = tuple(explore_matched.GROUPS["bonds"].split())


def build(signals, omit):
    """Rerank the remaining eight funds, keeping the four picks and BIL reserve."""
    require(isinstance(signals, dict) and signals.keys() == {*FUNDS, "BIL"},
            "Expected the full P39 bond universe")
    require(omit in FUNDS, "Expected one bond fund to omit")
    reduced = {name: rows for name, rows in signals.items() if name != omit}
    mix, _ = explore_matched.transfer(reduced, risky_count=8)
    return mix
