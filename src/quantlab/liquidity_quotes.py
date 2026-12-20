"""P44.2 optional private, timestamped bond quotes and linked executions."""

import csv
from datetime import date, datetime, timedelta
from decimal import Context, Decimal as D, localcontext
from io import StringIO
import re
from statistics import median

from quantlab.bond_omit import FUNDS
from quantlab.calendar import xnys
from quantlab.historian import require

HEADER = "symbol,quote_utc,bid,ask,fill_utc,side,shares,fill_price,commission_usd"
_SYMBOLS = {*FUNDS, "BIL"}
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)")


def _number(text, *, zero=False):
    require(re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,16})?", text), "Expected unsigned decimal")
    value = D(text)
    require(zero or value > 0, "Expected positive value")
    return value


def _time(text, calendar):
    require(_STAMP.fullmatch(text), "Expected an explicit UTC timestamp")
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("Invalid UTC timestamp") from None
    day = stamp.date()
    require(2011 <= day.year <= 2025 and calendar.is_session(day)
            and calendar.session_open(day) <= stamp <= calendar.session_close(day),
            "Timestamp outside a regular study session")
    return stamp


def parse(raw: bytes, *, symbols=_SYMBOLS):
    """Each symbol and quote instant identifies one observation, with at most one fill.

    Full spread is relative to midpoint. Realized cost uses total signed shortfall
    plus commissions divided by total midpoint notional. Price improvement may
    result in negative cost. These summaries describe only the supplied sample.
    """
    require(isinstance(raw, bytes) and 0 < len(raw) <= 64 << 20, "Expected quote CSV up to 64 MiB")
    try:
        rows = csv.reader(StringIO(raw.decode("utf-8"), newline=""), strict=True)
        require(next(rows, None) == HEADER.split(","), "Unexpected quote CSV header")
        calendar = xnys(date(2011, 1, 1), date(2025, 12, 31))
        quotes, fills, summary = set(), set(), {}
        with localcontext(Context(prec=90)):
            for row in rows:
                require(len(row) == 9, "Expected nine quote CSV columns")
                symbol, stamp, bid, ask, when, side, shares, price, commission = row
                require(symbol in symbols, "Unknown study symbol")
                quote = _time(stamp, calendar)
                require((symbol, quote) not in quotes, "Repeated quote")
                quotes.add((symbol, quote))
                bid, ask = _number(bid), _number(ask)
                require(bid <= ask, "Crossed quote")
                mid = (bid + ask) / 2
                data = summary.setdefault(symbol, dict(spreads=[], count=0, cost=D(0), notional=D(0)))
                data["spreads"].append(10000 * (ask - bid) / mid)
                if not any(row[4:]):
                    continue
                require(all(row[4:]) and side in ("BUY", "SELL"), "Expected a complete BUY or SELL fill")
                fill = _time(when, calendar)
                require(fill.date() == quote.date() and quote <= fill <= quote + timedelta(seconds=60),
                        "Invalid quote-to-fill interval")
                qty, price, commission = _number(shares), _number(price), _number(commission, zero=True)
                identity = (symbol, fill, side, qty, price)
                require(identity not in fills, "Repeated execution")
                fills.add(identity)
                data["count"] += 1
                data["cost"] += qty * ((price - mid) if side == "BUY" else (mid - price)) + commission
                data["notional"] += qty * mid
            require(summary, "No quote observations")
            return {s: dict(quotes=len(v["spreads"]), fills=v["count"],
                            median_spread_bp=str(median(v["spreads"])),
                            realized_bp=str(10000*v["cost"]/v["notional"]) if v["count"] else None)
                    for s,v in sorted(summary.items())}
    except (UnicodeDecodeError, csv.Error):
        raise ValueError("Malformed UTF-8 quote CSV") from None
