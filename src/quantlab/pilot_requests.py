"""P46.1 Offline SIP request parameters for two preselected P45 closes."""

from datetime import date, timedelta

from quantlab.calendar import xnys
from quantlab.historian import require
from quantlab.quote_coverage import SYMBOLS

SESSIONS = ("2025-01-02", "2025-07-01")


def build(targets):
    """Return two initial query parameter sets, keeping private orders local."""
    require(isinstance(targets, list) and len(SYMBOLS) == 27, "Expected P45 quote targets")
    calendar = xnys(date.fromisoformat(SESSIONS[0]), date.fromisoformat(SESSIONS[-1]))
    closes = {day: calendar.session_close(date.fromisoformat(day)) for day in SESSIONS}
    seen = {day: set() for day in SESSIONS}
    for row in targets:
        require(isinstance(row, dict) and isinstance(row.get("session"), str), "Invalid P45 session")
        day = row["session"]
        if day not in closes:
            continue
        symbol = row.get("symbol")
        require(isinstance(symbol, str) and symbol in SYMBOLS and symbol not in seen[day],
                "Unknown or duplicate pilot symbol")
        require(row.get("close_utc") == closes[day].strftime("%Y-%m-%dT%H:%M:%SZ"),
                "Unexpected pilot close")
        seen[day].add(symbol)

    queries = []
    for day, close in closes.items():
        require(seen[day] == SYMBOLS, "Incomplete pilot basket")
        # The historical endpoint includes both bounds. Keep the close excluded
        # without rounding the final nanosecond to Python datetime precision.
        queries.append(dict(symbols=",".join(sorted(seen[day])),
                            start=(close - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            end=(close - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S.999999999Z"),
                            feed="sip", sort="asc", asof=day, limit=10000))
    return queries
