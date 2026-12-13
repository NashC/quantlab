"""Single-fund historical price and action consistency checks. Never infer or repair an event."""

import re
from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab.calendar import xnys

_BAR_FIELDS = ("open", "high", "low", "close", "adjusted_close", "volume")
_BP = Decimal("0.0001")
_LARGE_MOVE = Decimal("0.30")


def _series(rows, *fields):
    if not isinstance(rows, (list, tuple)):
        raise ValueError(f"Supply an explicit sequence for {fields}")
    previous = None
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != {"date", *fields}
                or not isinstance(row["date"], str)):
            raise ValueError(f"Expected date and {fields}")
        day = date.fromisoformat(row["date"])
        if day.isoformat() != row["date"] or (previous and day <= previous):
            raise ValueError(f"Expected unique ascending YYYY-MM-DD dates for {fields}")
        previous = day
        values = []
        for key in fields:
            text = row[key]
            if (not isinstance(text, str) or len(text) > 38 or not re.fullmatch(r"[0-9]*\.?[0-9]+", text)
                    or not (value := Decimal(text))):
                raise ValueError(f"Expected positive fixed-point {key} on {day}")
            values.append(value)
        yield day, values


def _bp(value):
    if value is None:
        return None
    if not value:
        return "0"
    scaled = value / _BP
    # Preserve the usual 18 significant digits unless rounding would display
    # an actual breach (or near miss) as exactly the threshold.
    text = format(scaled, ".18g")
    if abs(Decimal(text)) == 1 and abs(scaled) != 1:
        difference = abs(abs(scaled) - 1)
        return format(scaled, f".{2 - difference.adjusted()}g")
    return text


def cash_factor_comparison(panel):
    """Compare two discount bases for cash-only events in a normalized panel.

    Keep this separate from acceptance flags. A small residual is evidence of a
    convention, not independent confirmation of a cash amount or trading price.
    """
    cash = {day: value for day, (value,) in _series(panel["dividends"], "amount")}
    splits = {row["date"] for row in panel["splits"]}
    bars = {row["date"]: row for row in panel["bars"]}
    if not cash or not bars:
        return {}
    start, end = (date.fromisoformat(d) for d in (min(bars), max(bars)))
    previous = None
    result = {}
    with localcontext(Context(prec=192)):
        for session in xnys(start, end).sessions_in_range(start, end):
            day = session.date()
            prior, previous = previous, bars.get(day.isoformat())
            if prior is None or previous is None or day not in cash or day.isoformat() in splits:
                continue
            p, c = Decimal(prior["close"]), Decimal(previous["close"])
            if min(p, c) <= cash[day]:
                continue
            # Implied factor = (prior adjusted / prior raw) / (ex adjusted / ex raw).
            numerator = Decimal(prior["adjusted_close"]) * c
            denominator = Decimal(previous["adjusted_close"]) * p
            row = dict(prior_date=prior["date"])
            for key, basis in (("prior_close_bp", p), ("ex_close_bp", c)):
                expected = denominator * (basis - cash[day])
                row[key] = _bp(abs(numerator * basis - expected) / expected)
            result[day.isoformat()] = row
    return result


def validate_history(bars, dividends, splits) -> dict:
    """Check consecutive XNYS closes, including dates with no reported actions.

    Inputs use raw OHLC, split-and-dividend adjusted closes, ex-date USD per
    post-split share and new shares per old share. Aggregate simultaneous cash
    components and omit zero cash dates before validation. Each supplied series
    must be explicit, sorted and unique by date. PASS means internal consistency
    only, never proof of complete coverage or correct provider accounting.
    """
    prices = {}
    for day, (op, high, low, close, adjusted, _) in _series(bars, *_BAR_FIELDS):
        if not low <= min(op, close) <= max(op, close) <= high:
            raise ValueError(f"Inconsistent OHLC on {day}")
        prices[day] = close, adjusted
    if not prices:
        raise ValueError("Expected historical bars")
    cash = {day: amount for day, (amount,) in _series(dividends, "amount")}
    ratios = {day: ratio for day, (ratio,) in _series(splits, "ratio")}
    if 1 in ratios.values():
        raise ValueError("A split must change the share count")
    first, last = min(prices), max(prices)
    try:
        sessions = [s.date() for s in xnys(first, last).sessions_in_range(first, last)]
    except (OverflowError, ValueError) as exc:
        raise ValueError("Unsupported historical date range") from exc

    flags = []

    def flag(day, reason, **details):
        flags.append(dict(date=day.isoformat(), reason=reason, **details))

    non_sessions = prices.keys() - set(sessions)
    for day in sorted(non_sessions):
        flag(day, "non_session")
    for day in sorted(cash.keys() | ratios.keys()):
        if day not in prices:
            flag(day, "action_without_bar")
        elif day in non_sessions:
            flag(day, "action_on_non_session")

    checked = 0
    max_return = max_factor = None
    previous = None
    # Inputs have at most 38 digits. Compare cross products before division
    # to keep exact 1 bp boundaries even when input scales differ.
    # Avoid inheriting caller traps, rounding or exponent limits during replay.
    with localcontext(Context(prec=192)):
        for day in sessions:
            if day not in prices:
                flag(day, "missing_session")
                previous = None
                continue
            close, adjusted = prices[day]
            if previous is None:
                if day in cash or day in ratios:
                    flag(day, "action_without_prior_close")
                previous = prices[day]
                continue
            prior, prior_adjusted = previous
            previous = prices[day]
            checked += 1
            split = ratios.get(day, Decimal(1))
            amount = cash.get(day, Decimal(0))

            # One old share now owns split shares plus cash on each new share.
            proceeds = split * (close + amount)
            delta = adjusted * prior - prior_adjusted * proceeds
            base = prior_adjusted * prior
            gap = abs(delta) / base
            max_return = max(max_return or 0, gap)
            if abs(delta) > _BP * base:
                flag(day, "return_gap", gap_bp=_bp(gap))
            # A missing split can affect raw and adjusted prices identically.
            if abs(proceeds - prior) >= _LARGE_MOVE * prior:
                flag(day, "large_move", return_bp=_bp((proceeds - prior) / prior))

            # A backward-adjusted series can instead discount the prior close
            # by the distribution. Compare implied vs expected factors separately.
            ex_basis = prior - split * amount
            if ex_basis <= 0:
                flag(day, "nonpositive_factor")
                continue
            base = adjusted * ex_basis
            delta = prior_adjusted * close * split - base
            gap = abs(delta) / base
            max_factor = max(max_factor or 0, gap)
            if abs(delta) > _BP * base:
                flag(day, "factor_gap", gap_bp=_bp(gap))
        if not checked:
            flag(first, "no_adjacent_sessions")
        flags.sort(key=lambda item: item["date"])
        return dict(
            status="REVIEW" if flags else "PASS", flags=flags, bars=len(prices),
            dividends=len(cash), splits=len(ratios), returns_checked=checked,
            max_return_gap_bp=_bp(max_return), max_factor_gap_bp=_bp(max_factor),
            tolerance_bp=1, large_move_bp=int(_LARGE_MOVE / _BP),
        )
