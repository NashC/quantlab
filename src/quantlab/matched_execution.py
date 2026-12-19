"""P39.3 execute all matched benchmarks under the P38 accounting conventions."""

from quantlab import mix_execution
from quantlab.historian import require

NAMES = ("mix", "equal", "bills", "risk", "fixed")


def evaluate(panel, schedules):
    """Score continuous, independently reconciled accounts over 2011–2025."""
    require(isinstance(panel, dict) and len(panel) in (10, 19) and "BIL" in panel,
            "Expected nine or eighteen risk funds and BIL")
    require(isinstance(schedules, dict) and schedules.keys() == set(NAMES),
            "Expected all five P39 schedules")
    accounts, _ = mix_execution._execute(panel, schedules, NAMES)
    return accounts
