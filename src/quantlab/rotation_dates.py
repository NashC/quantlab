"""Frozen whole-year XNYS rotation windows, including history for 252 returns."""

from bisect import bisect_left
from datetime import date
from functools import lru_cache

from quantlab.calendar import xnys
from quantlab.historian import require


def years(spec):
    if spec is None:
        return 2017, 2025
    require(type(spec) is dict and ("start_year" in spec) == ("end_year" in spec),
            "Supply both rotation years or neither")
    start, end = spec.get("start_year", 2017), spec.get("end_year", 2025)
    require(type(start) is int and type(end) is int and 2011 <= start <= end <= 2025,
            "Choose ordered whole years from 2011 through 2025")
    return start, end


@lru_cache(maxsize=120)
def _window(start, end):
    opening = date(start - 2, 12, 1)
    closing = date(end, 12, 31)
    stamps = xnys(opening, closing).sessions_in_range(opening, closing)
    days = tuple(s.date().isoformat() for s in stamps)
    first = bisect_left(days, f"{start}-01-01")
    # Keep the original December close. Short years need extra warm-up
    # sessions for all 252 daily returns through the prior trading close.
    anchor = bisect_left(days, f"{start-1}-01-01") - 1
    require(first >= 253 and anchor >= 0, "Incomplete rotation calendar")
    return days[min(anchor, first-253):], days[first]


def sessions(spec=None):
    return list(_window(*years(spec))[0])


def entry(spec=None):
    return _window(*years(spec))[1]
