"""P40.1 Compare the same targets across trading schedules and fee levels."""

from quantlab import mix_execution
from quantlab.historian import require

NAMES = ("mix", "bills", "fixed")
CASES = {f"{mode}{cost}": (cost, mode)
         for mode in ("monthly", "quarterly") for cost in (5, 15, 30)}


def evaluate(panel, schedules):
    """Trade quarterly targets on the first close of January, April, July and October."""
    require(isinstance(panel, dict) and len(panel) in (10, 19) and "BIL" in panel,
            "Expected nine or eighteen funds plus BIL")
    require(isinstance(schedules, dict) and schedules.keys() == set(NAMES),
            "Expected the mix and both BIL controls")
    accounts, _ = mix_execution._execute(panel, schedules, NAMES, cases=CASES)
    return accounts
