"""P35.1 select one relative momentum horizon from three completed calendar years."""

from bisect import bisect_left
from decimal import Context, localcontext
from math import prod

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number

CANDIDATES = ("relative_105", "relative_126", "relative_147")


def choose(ledgers):
    """Use net holding returns including costs. Exact ties go to the shortest horizon."""
    require(isinstance(ledgers, dict) and ledgers.keys() == set(CANDIDATES), "Expected three relative rules")
    days = history_accounts.sessions()
    changes = {}
    for name in CANDIDATES:
        rows = ledgers[name]
        require(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(r, dict) and r.get("date") == day for r, day in zip(rows, days, strict=True)),
                "Unexpected selection calendar")
        changes[name] = [_ledger_number(r, "net_return") for r in rows]
        require(min(changes[name]) > -1, "Invalid portfolio growth")

    decisions = []
    with localcontext(Context(prec=80)):
        for year in range(2011, 2026):
            start = bisect_left(days, str(year-3))
            stop = bisect_left(days, str(year))
            scores = {k: prod(1 + x for x in changes[k][start:stop]) - 1 for k in CANDIDATES}
            decisions.append(dict(year=year, start=days[start], through=days[stop-1],
                                  winner=max(CANDIDATES, key=scores.__getitem__),
                                  scores={k: str(v) for k, v in scores.items()}))
    return decisions
