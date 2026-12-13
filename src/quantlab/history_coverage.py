"""Audit historical ETF session coverage without modifying or filling source rows."""

from collections import Counter
from collections.abc import Iterable
from datetime import date
from functools import lru_cache
from itertools import groupby

from quantlab.calendar import xnys

# Earliest targeted closes, not fund formation dates. See HISTORY_COVERAGE.md.
STARTS = {
    "SPY": date(1993, 1, 29),
    "BIL": date(2007, 5, 30),
    "QQQ": date(1999, 3, 10),
    "IWM": date(2000, 5, 26),
    "EFA": date(2001, 8, 17),
    "EEM": date(2003, 4, 11),
    "TLT": date(2002, 7, 26),
    "IEF": date(2002, 7, 26),
    "GLD": date(2004, 11, 18),
    "VNQ": date(2004, 9, 29),
}


@lru_cache(maxsize=2)
def _calendar(through: date):
    # Reuse the same schedule across a complete audit of the ten funds.
    return xnys(min(STARTS.values()), through)


def coverage(symbol: str, dates: Iterable[date], *, through: date) -> dict:
    """Count distinct XNYS sessions through an inclusive cutoff, irrespective of row order."""
    if symbol not in STARTS:
        raise ValueError(f"Unknown historical ETF {symbol}")
    start = STARTS[symbol]
    if type(through) is not date or through < start:
        raise ValueError(f"Expected a cutoff date on or after {start} for {symbol}")
    rows = Counter()
    for day in dates:
        if type(day) is not date:
            raise ValueError("Expected session dates without a time component")
        rows[day] += 1

    expected = [day.date() for day in _calendar(through).sessions_in_range(start, through)]
    observed = [day for day in expected if day in rows]
    duplicates = {day.isoformat(): count for day, count in sorted(rows.items()) if count > 1}
    unexpected = {day.isoformat(): rows[day] for day in sorted(rows.keys() - set(expected))}

    gaps = []
    for present, group in groupby(expected, rows.__contains__):
        if present:
            continue
        missing = list(group)
        if not observed:
            kind = "entire"
        elif missing[0] == expected[0]:
            kind = "leading"
        elif missing[-1] == expected[-1]:
            kind = "trailing"
        else:
            kind = "internal"
        gaps.append({
            "kind": kind, "first": missing[0].isoformat(), "last": missing[-1].isoformat(),
            "sessions": len(missing),
        })
    return {
        "symbol": symbol, "through": through.isoformat(),
        "status": "REVIEW" if gaps or duplicates or unexpected else "PASS",
        "expected_first": expected[0].isoformat(), "expected_last": expected[-1].isoformat(),
        "observed_first": observed[0].isoformat() if observed else None,
        "observed_last": observed[-1].isoformat() if observed else None,
        "expected_sessions": len(expected), "observed_sessions": len(observed),
        "rows": rows.total(), "missing_sessions": len(expected) - len(observed), "gaps": gaps,
        "duplicate_rows": sum(count - 1 for count in duplicates.values()), "duplicates": duplicates,
        "unexpected_rows": sum(unexpected.values()), "unexpected": unexpected,
    }
