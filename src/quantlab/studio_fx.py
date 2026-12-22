"""Translate a generated Toronto sleeve into USD on Toronto closes only."""
from datetime import date, datetime, timedelta
from fractions import Fraction
from re import fullmatch

import exchange_calendars

from quantlab import studio_cad as cad
from quantlab.historian import require


def _closes():
    cal = exchange_calendars.get_calendar("XTSE", start=date(2024, 12, 1), end=date(2025, 12, 31))
    return {day: cal.session_close(day).to_pydatetime() for day in cad.pilot.sessions()}


def _fixture(closes):
    # Deliberate currency shock around the Toronto holiday to test attribution.
    return {day: dict(observed=close-timedelta(minutes=15), available=close-timedelta(minutes=5),
                      usd_per_cad="0.70" if day < "2025-07-01" else "0.75")
            for day, close in closes.items()}


def _quote(quote, close):
    seen, known = quote["observed"], quote["available"]
    require(all(isinstance(t, datetime) and t.tzinfo is not None and t.utcoffset() == timedelta(0)
                for t in (seen, known)), "Expected UTC timestamps")
    require(close-timedelta(hours=1) <= seen <= known <= close, "Stale or unavailable rate")
    raw = quote.get("usd_per_cad")
    require(isinstance(raw, str) and fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,18})?", raw),
            "Expected decimal USD per CAD")
    rate = Fraction(raw)
    require(rate > 0, "Nonpositive CAD conversion")
    return rate


def rehearse(targets_bp, fee_bp=5, conversion_bp=10):
    """Fund CAD 10,000 from USD once. Translate marks without liquidating the sleeve."""
    require(type(conversion_bp) is int and 0 <= conversion_bp < 10000, "Invalid FX fee")
    account = cad.rehearse(targets_bp, fee_bp)
    closes = _closes()
    quotes = _fixture(closes)
    require(list(closes) == ["2024-12-31"] + [row["day"] for row in account["rows"]]
            and quotes.keys() == closes.keys(), "Missing or off-calendar FX date")
    cost = Fraction(conversion_bp, 10000)
    previous = Fraction(account["initial_cad"])
    rows = []
    for i, (day, close) in enumerate(closes.items()):
        quote = quotes[day]
        rate = _quote(quote, close)
        if i == 0:
            previous_rate = rate
            funding = previous * rate
            entry_fee = funding * cost
            paid = funding + entry_fee
            cumulative = -entry_fee
            local = fx = Fraction(0)
            value = previous
        else:
            value = Fraction(account["rows"][i-1]["value_cad"])
            local = (value-previous) * rate
            fx = previous * (rate-previous_rate)
            cumulative += local + fx
        mark = value * rate
        require(paid+cumulative == mark, "USD translation failed to reconcile")
        rows.append(dict(day=day, close_utc=close.isoformat(), observed_utc=quote["observed"].isoformat(),
                         available_utc=quote["available"].isoformat(), usd_per_cad=cad._text(rate),
                         value_cad=cad._text(value), mark_usd=cad._text(mark),
                         local_pnl_usd=cad._text(local), fx_pnl_usd=cad._text(fx),
                         conversion_fee_usd=cad._text(entry_fee) if not i else "0",
                         cumulative_pnl_usd=cad._text(cumulative)))
        previous, previous_rate = value, rate
    return dict(synthetic=True, research_authorized=False, performance_enabled=False,
                calendar="XTSE", calendar_version=account["calendar_version"], currency="USD",
                paid_usd=cad._text(paid), conversion_bp=conversion_bp, fee_bp=fee_bp, rows=rows)
