"""Offline iShares NAV and net issuance estimates for source diagnostics only."""

import re
from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab.calendar import xnys
from quantlab.history_workbooks import _MONTHS, _NAMES, _sheet

SYMBOLS = tuple(sorted(_NAMES))
_COLUMNS = ["As Of", "NAV per Share", "Ex-Dividends", "Shares Outstanding"]
# Review dates only. These are not a complete corporate-action ledger. See FUND_FLOWS.md.
_SPLITS = {
    "EEM": {date(2005, 6, 9), date(2008, 7, 24)},
    "EFA": {date(2005, 6, 9)},
    "IWM": {date(2005, 6, 9)},
}


def _observations(symbol, data):
    if symbol not in SYMBOLS or len(data) > 32 * 1024 * 1024:
        raise ValueError("Expected a supported iShares workbook up to 32 MiB")
    text = data.decode("utf-8-sig")
    holdings = _sheet(text, "Holdings")
    next(holdings, None)
    if next(holdings, None) != [_NAMES[symbol]]:
        raise ValueError(f"Wrong iShares workbook for {symbol}")
    rows = _sheet(text, "Historical")
    fields = next(rows, [])
    if fields not in (_COLUMNS, _COLUMNS + ["Non-FV NAV"]):
        raise ValueError("Unknown iShares historical columns")
    observations = {}
    for row in rows:
        if len(row) != len(fields):
            raise ValueError("Unexpected iShares historical row width")
        stamp, price, _, count = row[:4]
        if not re.fullmatch(r"[A-Z][a-z]{2} [0-9]{2}, 20[0-9]{2}", stamp):
            raise ValueError("Invalid iShares observation date")
        day = date(int(stamp[8:]), _MONTHS.index(stamp[:3]) + 1, int(stamp[4:6]))
        if day in observations:
            raise ValueError("Duplicate iShares observation date")
        if price != "--" and (not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,10})?", price)
                              or Decimal(price) <= 0):
            raise ValueError("Invalid NAV per share")
        if count != "--" and not re.fullmatch(r"[1-9][0-9]{0,11}", count):
            raise ValueError("Invalid shares outstanding")
        observations[day] = (None if price == "--" else Decimal(price),
                             None if count == "--" else int(count))
    if not observations:
        raise ValueError("Empty iShares history")
    return observations


def _jump(a, b):
    # Symmetric ratio screen. This also flags potentially legitimate large flows.
    return max(a, b) * 4 >= min(a, b) * 5


def parse(symbol: str, data: bytes) -> list[dict]:
    """Preserve all observations, estimating USD flow only across comparable sessions."""
    observations = _observations(symbol, data)
    first, last = min(observations), max(observations)
    sessions = {s.date(): i for i, s in enumerate(xnys(first, last).sessions_in_range(first, last))}
    if observations.keys().isdisjoint(sessions):
        raise ValueError("No XNYS observations")
    result = []
    previous = None
    previous_jump = False
    with localcontext(Context(prec=34)):
        for day, (nav, shares) in sorted(observations.items()):
            flow = None
            if day not in sessions:
                status = "non_session"
            elif nav is None or shares is None:
                status = "missing_input"
            elif day in _SPLITS.get(symbol, ()):
                status = "split_review"
            elif previous is None:
                status = "first_session"
            elif sessions[day] != sessions[previous] + 1:
                status = "session_gap"
            else:
                old_nav, old_shares = observations[previous]
                if old_nav is None or old_shares is None:
                    status = "missing_previous"
                elif _jump(old_nav, nav) or _jump(old_shares, shares):
                    status = "basis_review"
                elif previous_jump:
                    status = "previous_basis_review"
                else:
                    status = "estimated"
                    flow = format(nav * (shares - old_shares), "f")
            if day in sessions:
                previous = day
                previous_jump = status == "basis_review"
            result.append(dict(date=day.isoformat(), symbol=symbol, nav_usd=None if nav is None else format(nav, "f"),
                               shares_outstanding=shares, flow_status=status, net_flow_usd=flow))
    return result


def summarize(rows, start: date, end: date):
    """Aggregate only if every requested session has a usable prior-session interval."""
    if start > end or start.year < 2000 or end.year > 2099:
        raise ValueError("Invalid flow window")
    calendar = xnys(start, end)
    days = [s.date().isoformat() for s in calendar.sessions_in_range(start, end)]
    if not days:
        raise ValueError("Window includes no XNYS sessions")
    by_date = {r["date"]: r for r in rows}
    if len(by_date) != len(rows) or len({r["symbol"] for r in rows}) != 1:
        raise ValueError("Expected distinct observations from one fund")
    excluded = []
    with localcontext(Context(prec=40)):
        total = Decimal(0)
        for day in days:
            row = by_date.get(day)
            if row is None or row["flow_status"] != "estimated":
                excluded.append({"date": day, "reason": row["flow_status"] if row else "missing_session"})
            else:
                total += Decimal(row["net_flow_usd"])
    return dict(first=days[0], last=days[-1], expected_intervals=len(days),
                estimated_intervals=len(days) - len(excluded), excluded=excluded,
                net_flow_usd=None if excluded else format(total, "f"))