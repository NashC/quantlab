"""P46.3 select one final pre-close quote from one symbol's complete pages.

Each event needs a UTC Z timestamp t with up to nine fractional digits.
The final event must have positive numeric bp and ap prices, positive whole
bs and as sizes, and exactly c=["R"]. This narrow pilot filter excludes
unreviewed conditions. Venue and tape fields are ignored. Decode source
prices with parse_float=Decimal to avoid binary rounding.
"""
from datetime import datetime, timedelta
from decimal import Decimal
import re

from quantlab.historian import require

_TIME = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?Z")


def _instant(value):
    match = _TIME.fullmatch(value) if isinstance(value, str) else None
    require(match is not None, "Expected UTC quote timestamp")
    # Parse seconds separately because datetime truncates to microseconds.
    return datetime.fromisoformat(match[1]), int((match[2] or "").ljust(9, "0"))


def _positive(value):
    if type(value) not in (int, float, Decimal):
        return None
    number = Decimal(str(value))
    if number.is_finite() and 0 < number < 10**16 and number.as_tuple().exponent >= -16:
        return number
    return None


def select(events, close_utc):
    """Consider [close minus 60 seconds, close), then validate the final state."""
    require(isinstance(events, list), "Expected quote events")
    close, _ = _instant(close_utc)
    require(len(close_utc) == 20, "Expected scheduled UTC close in whole seconds")
    start = close - timedelta(minutes=1)
    latest = None
    final = None
    tied = False
    for event in events:
        try:
            stamp = _instant(event.get("t") if isinstance(event, dict) else None)
        except ValueError:
            # Unknown ordering makes the latest event impossible to establish.
            return dict(state="INVALID_TIMESTAMP")
        if start <= stamp[0] < close:
            if latest is None or stamp > latest:
                latest, final, tied = stamp, event, False
            elif stamp == latest:
                tied = True

    if final is None:
        return dict(state="OUTSIDE_WINDOW" if events else "MISSING")
    if tied:
        return dict(state="AMBIGUOUS")
    if final.get("c") != ["R"]:
        return dict(state="CONDITION")
    for field in ("bs", "as"):
        size = _positive(final.get(field))
        if size is None or size != size.to_integral_value():
            return dict(state="INVALID_SIZE")
    bid = _positive(final.get("bp"))
    ask = _positive(final.get("ap"))
    if bid is None or ask is None:
        return dict(state="INVALID_PRICE")
    if bid > ask:
        return dict(state="CROSSED")
    return dict(state="MATCHED", stamp=final["t"], bid=format(bid, "f"), ask=format(ask, "f"))
