"""P45.3 Measure modeled ticket coverage by observed pre-close quotes."""

import csv
from datetime import date, datetime, timedelta
from decimal import Context, Decimal as D, localcontext
from io import StringIO

from quantlab import liquidity_quotes, liquidity_volume
from quantlab.calendar import xnys
from quantlab.explore_general import GROUPS
from quantlab.fee_trades import TICKET_FLOOR
from quantlab.historian import require
from quantlab.research_engine import _date, _ledger_number

SYMBOLS = frozenset((*liquidity_volume.SYMBOLS, *GROUPS["countries"].split(),
                     *GROUPS["real_assets"].split()))


def _latest(raw, closes):
    """Validate the entire sample, including unused rows and linked fills."""
    latest = {}
    if raw is None:
        return latest
    liquidity_quotes.parse(raw, symbols=SYMBOLS)
    rows = csv.reader(StringIO(raw.decode("utf-8"), newline=""), strict=True)
    next(rows)
    for symbol, stamp, bid, ask, *_ in rows:
        instant = datetime.fromisoformat(stamp)
        key = symbol, instant.date()
        close = closes.get(key)
        if close is not None and close - timedelta(seconds=60) <= instant < close:
            if key not in latest or instant > latest[key][0]:
                latest[key] = instant, D(bid), D(ask)
    return latest


def evaluate(targets, raw=None, *, matches=None):
    """Weight half spreads by matched gross trade dollars. Never infer a fill."""
    require(isinstance(targets, list), "Expected a list of quote targets")
    calendar = xnys(date(2011, 1, 1), date(2025, 12, 31))
    closes = {}
    for target in targets:
        require(isinstance(target, dict) and target.get("symbol") in SYMBOLS
                and isinstance(target.get("orders"), dict) and target["orders"],
                "Invalid quote target")
        day = _date(target.get("session"))
        key = target["symbol"], day
        require(key not in closes and 2011 <= day.year <= 2025 and calendar.is_session(day),
                "Duplicate or invalid quote session")
        close = calendar.session_close(day)
        require(target.get("close_utc") == close.isoformat().replace("+00:00", "Z"),
                "Expected scheduled XNYS close")
        closes[key] = close

    latest = _latest(raw, closes)
    if matches is not None:
        matches.update({(symbol, day.isoformat()): stamp.isoformat()
                        for (symbol, day), (stamp, _, _) in latest.items()})
    totals = {}
    with localcontext(Context(prec=90)):
        for key, target in zip(closes, targets, strict=True):
            quote = latest.get(key)
            for portfolio, trade in target["orders"].items():
                require(isinstance(portfolio, str) and portfolio.strip(), "Invalid portfolio")
                size = abs(_ledger_number({"trade_usd": trade}, "trade_usd"))
                require(size >= TICKET_FLOOR, "Expected a nonzero modeled ticket")
                stats = totals.setdefault(portfolio, dict(tickets=0, matched=0, gross=D(0),
                                                          covered=D(0), weighted=D(0)))
                stats["tickets"] += 1
                stats["gross"] += size
                if quote is not None:
                    _, bid, ask = quote
                    stats["matched"] += 1
                    stats["covered"] += size
                    stats["weighted"] += size * 10000 * (ask - bid) / (ask + bid)
        return {name: dict(tickets=v["tickets"], matched=v["matched"], gross=str(v["gross"]),
                           covered=str(v["covered"]),
                           half_spread_bp=str(v["weighted"] / v["covered"]) if v["matched"] else None)
                for name, v in sorted(totals.items())}
