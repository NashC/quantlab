"""P49.1 Isolate changed threshold decisions between shared resets."""
from itertools import groupby

from quantlab import history_accounts
from quantlab.historian import require


def build(frozen, revised):
    """Revert one episode at a time, holding all other revised decisions fixed.

    The schedules share monthly targets and a fill delay. Only a common reset
    restores equal weights, even if neither account traded for several months.
    Relative wealth may still differ after that reset.
    """
    days = history_accounts.sessions()
    monthly = {day for i, day in enumerate(days) if not i or days[i-1][:7] != day[:7]}
    for dates in (frozen, revised):
        require(isinstance(dates, (set, frozenset)) and days[0] in dates and dates <= monthly,
                "Expected first-session decisions including entry")

    shared = frozen & revised
    scored = sorted(day for day in frozen | revised if day >= "2011-01-01")
    episodes = []
    for common, dates in groupby(scored, key=shared.__contains__):
        if common:
            continue
        changed = list(dates)
        episodes.append(dict(start=changed[0], end=changed[-1],
                             added=[d for d in changed if d in revised],
                             skipped=[d for d in changed if d in frozen],
                             reverted=sorted(revised.symmetric_difference(changed))))
    return episodes
