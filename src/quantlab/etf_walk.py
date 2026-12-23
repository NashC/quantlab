"""Annual selection diagnostics for fixed ETF Lab accounts."""
from datetime import date
from functools import lru_cache
from math import isfinite

from quantlab.calendar import xnys
from quantlab.historian import require


@lru_cache(maxsize=32)
def _calendar(first, last):
    start, end = date(first, 1, 1), date(last, 12, 31)
    sessions = xnys(start, end).sessions_in_range(start, end)
    return tuple(s.date().isoformat() for s in sessions)


def evaluate(days, paths):
    """Rank on two full XNYS years, then read one unseen year on the same account.

    Returns are close-to-close. At inception use the Lab's pre-fee capital.
    Each fold is a separate diagnostic, without a synthetic combined NAV.
    """
    report = dict(folds=[], limitations=[
        "Retrospective fixed universe and candidate list. Selection uses two prior years.",
        "Each test uses the selected account's existing holdings. Switching costs and execution delays between strategies are omitted.",
        "Returns are separate diagnostics. Do not compound them as a tradable portfolio.",
    ])
    require("benchmark" in paths and all(isinstance(key, str) for key in paths),
            "Expected named strategies and a benchmark")
    require(all(len(path) == len(days) and all(isfinite(x) and x > 0 for x in path)
                for path in paths.values()), "Expected aligned positive wealth paths")
    require(all(a < b for a, b in zip(days, days[1:])), "Expected ordered unique trading dates")
    candidates = sorted(key for key in paths if key != "benchmark")
    if not days or not candidates:
        return report
    first, last = date.fromisoformat(days[0]).year, date.fromisoformat(days[-1]).year
    if last - first < 2:
        return report
    calendar = _calendar(first, last)
    by_year = {}
    for day in calendar:
        by_year.setdefault(int(day[:4]), []).append(day)
    positions = {day:i for i,day in enumerate(days)}
    require(positions.keys() <= set(calendar), "Unexpected non-trading day")
    complete = {}
    for year, sessions in by_year.items():
        start = positions.get(sessions[0])
        if start is None or list(days[start:start+len(sessions)]) != sessions:
            continue
        if year > first and (not start or days[start-1] != by_year[year-1][-1]):
            continue
        complete[year] = (start, start+len(sessions)-1)

    def change(key, start, end):
        path = paths[key]
        initial = float(path[start-1]) if start else 10000.
        return float(path[end])/initial-1

    for year in range(first+2, last+1):
        if not all(y in complete for y in (year-2, year-1, year)):
            continue
        start, end = complete[year]
        scores = {key:change(key, complete[year-2][0], start-1) for key in candidates}
        # Candidates are sorted so an exact tie is independent of insertion order.
        winner = max(candidates, key=scores.get)
        report["folds"].append(dict(year=year, winner=winner, training_return=scores[winner],
                                    test_return=change(winner, start, end),
                                    benchmark_return=change("benchmark", start, end)))
    return report
