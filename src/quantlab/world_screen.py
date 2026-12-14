"""Offline triage of one EODHD address. No corrections or research approval."""

import re
from bisect import bisect_right
from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab import historian as h

SCREEN_VERSION = 2
_NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
Finding = tuple[str, str, str, int, str]
_SEVERITY = ("BLOCK", "REVIEW", "INFO")
_PRICE_FIELDS = ("open", "high", "low", "close", "adjusted_close", "volume")


class _Findings:
    """Store a count and the first example per rule, never raw provider strings."""

    def __init__(self):
        self.groups = {}

    def add(self, severity, kind, reason, detail):
        key = (severity, kind, reason)
        if key in self.groups:
            self.groups[key][0] += 1
        else:
            self.groups[key] = [1, detail]

    def rows(self):
        return [(*k, *self.groups[k]) for k in sorted(
            self.groups, key=lambda k: (_SEVERITY.index(k[0]), k[1], k[2]))]


def _currency(value):
    return isinstance(value, str) and value.isascii() and value.isalpha() and len(value) == 3


def _identity(market, code, listings, findings):
    if not h.MARKET.fullmatch(market) or not h.ENCODED_SYMBOL.fullmatch(code):
        findings.add("BLOCK", "address", "unsupported", "Outside the address grammar")
    if not listings or any((r.get("market"), r.get("code")) != (market, code) for r in listings):
        findings.add("BLOCK", "address", "listing_mismatch", "Missing or mismatched listing")
    elif len(listings) > 1:
        findings.add("BLOCK", "address", "ambiguous_identity", f"{len(listings)} directory entries")
    else:
        currency = listings[0].get("currency")
        if _currency(currency):
            return currency
        findings.add("REVIEW", "address", "unknown_currency", "Check the listing currency")
    return None


def _number(value):
    # Decoded JSON uses int and Decimal. Bound string-encoded numbers and
    # exponents before arithmetic, especially when forming split ratios.
    if type(value) is int:
        value = Decimal(value)
    elif not isinstance(value, Decimal):
        if isinstance(value, float):
            value = str(value)
        if not isinstance(value, str) or len(value) > 128 or not _NUMERIC.fullmatch(value):
            raise ValueError
        value = Decimal(value)
    if not value.is_finite() or not -128 <= value.adjusted() <= 128:
        raise ValueError
    return value


def _dated(kind, rows, findings, seen):
    previous = None
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            findings.add("BLOCK", kind, "invalid_row", f"ordinal {i}")
            continue
        try:
            day = date.fromisoformat(row["date"])
            if day.isoformat() != row["date"]:
                raise ValueError
        except (KeyError, ValueError, TypeError):
            findings.add("BLOCK", kind, "invalid_date", f"ordinal {i}")
            continue
        if day in seen:
            findings.add("BLOCK" if kind == "eod" else "REVIEW", kind, "duplicate_date", str(day))
        if previous and day < previous:
            findings.add("BLOCK", kind, "date_order", str(day))
        previous = day
        seen.add(day)
        yield i, day, row


def _payment(row, day, findings):
    # Special distributions can have an ex-date after payment. Flag for
    # interpretation and keep the reported ex-date in the adjustment check.
    for field in ("declaration", "record", "payment"):
        key = field + "Date"
        if row.get(key) is None:
            continue
        try:
            parsed = date.fromisoformat(row[key])
            if parsed.isoformat() != row[key]:
                raise ValueError
        except (TypeError, ValueError):
            findings.add("REVIEW", "div", f"invalid_{field}_date", str(day))
            continue
        if key == "paymentDate" and parsed < day:
            findings.add("REVIEW", "div", "payment_before_ex_date", str(day))
    if row.get("value") is not None:
        try:
            if _number(row["value"]) <= 0:
                raise ValueError
        except (ValueError, ArithmeticError):
            findings.add("REVIEW", "div", "invalid_adjusted_cash", str(day))


def _events(kind, rows, currency, findings):
    events = {}
    for _, day, row in _dated(kind, rows, findings, set()):
        # Never invent a same-day event ordering, sum or currency conversion.
        duplicate = day in events
        events[day] = None
        try:
            if kind == "div":
                _payment(row, day, findings)
                amount = _number(row["unadjustedValue"])
                if amount <= 0 or not _currency(row.get("currency")):
                    raise ValueError
                if currency != row["currency"]:
                    if currency:
                        findings.add("REVIEW", kind, "currency_mismatch", str(day))
                    continue
            else:
                value = row["split"]
                if not isinstance(value, str) or len(value) > 257:
                    raise ValueError
                a, b = map(_number, value.split("/"))
                if a <= 0 or b <= 0 or a == b:
                    raise ValueError
                amount = a / b
        except (KeyError, ValueError, TypeError, ArithmeticError, AttributeError):
            findings.add("BLOCK", kind, "invalid_cash" if kind == "div" else "invalid_split", str(day))
            continue
        if not duplicate:
            events[day] = amount
    return events


def _movement(before, after, cash, ratio, event_days, findings):
    prior, close0, adj0 = before
    day, close, adj = after
    if day <= prior:
        return
    if (day - prior).days > 14:
        findings.add("REVIEW", "eod", "calendar_gap", f"{prior} to {day}")
        return
    if abs(adj - adj0) * 10 >= 3 * adj0:
        findings.add("REVIEW", "eod", "large_adjusted_move", str(day))
    if event_days is None or cash is None or ratio is None:
        return
    # An intervening action lacks a price on its own date. Report the
    # missing bar instead of treating the next adjustment as unexplained.
    index = bisect_right(event_days, prior)
    if index < len(event_days) and event_days[index] < day:
        return
    # Compare adjusted growth to both common dividend conventions. Skip
    # simultaneous actions because the cash share basis may be ambiguous.
    if cash and ratio != 1:
        findings.add("REVIEW", "address", "simultaneous_actions", str(day))
        return
    if not cash and ratio == 1:
        if abs(adj * close0 - adj0 * close) * 1000 > adj0 * close:
            findings.add("REVIEW", "eod", "unexplained_adjustment", str(day))
        return
    basis = close0 / ratio
    if basis <= cash:
        findings.add("REVIEW", "div", "nonpositive_ex_basis", str(day))
        return
    observed = adj / adj0
    backward = close / (basis - cash)
    reinvested = (close + cash) / basis
    if all(abs(observed - expected) * 1000 > expected for expected in (backward, reinvested)):
        findings.add("REVIEW", "div" if cash else "splits", "action_adjustment_gap", str(day))


def _prices(rows, dividends, splits, complete, findings):
    dates = set()
    event_days = sorted(dividends.keys() | splits.keys()) if complete else None
    previous = None
    zeros = 0
    for i, day, row in _dated("eod", rows, findings, dates):
        try:
            op, high, low, close, adj, volume = (_number(row[k]) for k in _PRICE_FIELDS)
        except (KeyError, TypeError, ValueError, ArithmeticError):
            findings.add("BLOCK", "eod", "invalid_fields", str(day))
            continue
        if min(close, adj) <= 0 or volume < 0:
            findings.add("BLOCK", "eod", "invalid_close_or_volume", str(day))
            continue
        if not 0 < low <= min(op, close) <= max(op, close) <= high:
            findings.add("REVIEW", "eod", "price_range", str(day))
        if not volume:
            zeros += 1
            findings.add("INFO", "eod", "zero_volume", str(day))
        current = day, close, adj
        if previous and i == previous[0] + 1:
            _movement(previous[1], current, dividends.get(day, 0), splits.get(day, 1), event_days, findings)
        previous = i, current
    if rows and zeros == len(rows):
        findings.add("REVIEW", "eod", "all_zero_volume", "No positive volume reported")
    if len(rows) == 1 and previous:
        findings.add("REVIEW", "eod", "single_price", "No observed return interval")
    if dates:
        first, last = min(dates), max(dates)
        for kind, events in (("div", dividends), ("splits", splits)):
            for day in events:
                if day < first or day > last:
                    findings.add("INFO", kind, "outside_price_span", str(day))
                elif day not in dates:
                    findings.add("REVIEW", kind, "missing_event_bar", str(day))
                elif day == first:
                    findings.add("INFO", kind, "no_prior_bar", str(day))


def screen(market: str, code: str, listings: list[dict], histories: dict[str, list]) -> list[Finding]:
    """Group findings by severity, endpoint and reason. An absent key means pending."""
    findings = _Findings()
    currency = _identity(market, code, listings, findings)
    for kind in h.KINDS:
        if kind not in histories:
            findings.add("BLOCK", kind, "pending", "No saved response")
    if "eod" in histories and not histories["eod"]:
        findings.add("BLOCK", "eod", "empty", "Saved response contains no prices")
    with localcontext(Context(prec=40)):
        dividends = _events("div", histories.get("div", []), currency, findings)
        splits = _events("splits", histories.get("splits", []), currency, findings)
        complete = "div" in histories and "splits" in histories
        _prices(histories.get("eod", []), dividends, splits, complete, findings)
    return findings.rows()
