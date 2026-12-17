"""Point-in-time paired closes for the offline SPY/BIL observation rehearsal."""

from datetime import UTC, datetime
from decimal import Context, Decimal, localcontext
from itertools import pairwise

from quantlab import research_engine
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes

_SYMBOLS = ("SPY", "BIL")


def utc(value):
    """Parse a canonical UTC timestamp at whole-second precision."""
    if isinstance(value, str) and len(value) == 25:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is UTC and stamp.isoformat(timespec="seconds") == value:
            return stamp
    raise ValueError("Expected a UTC timestamp in YYYY-MM-DDTHH:MM:SS+00:00 format")


def _economics(row):
    values = []
    for symbol in _SYMBOLS:
        terms = row[symbol]
        if not isinstance(terms, dict) or terms.keys() != {"close", "cash", "split"}:
            raise ValueError(f"Expected complete {symbol} close, cash and split terms")
        close, cash, split = (research_engine._amount(terms[key]) for key in ("close", "cash", "split"))
        if close <= 0 or split <= 0:
            raise ValueError(f"Expected a positive {symbol} close and split")
        values.extend((close, cash, split))
    return tuple(values)


def _copy(row):
    # Keep validated evidence separate from caller-owned dictionaries.
    return dict(row, SPY=row["SPY"].copy(), BIL=row["BIL"].copy())


def validate(sessions, observations):
    """Index complete deliveries in receipt order. An outage leaves an empty list."""
    if not isinstance(sessions, list) or not sessions or not isinstance(observations, list):
        raise ValueError("Expected a session list and an observation list")
    dates = [research_engine._date(day) for day in sessions]
    if any(a >= b for a, b in pairwise(dates)):
        raise ValueError("Expected strictly increasing observation sessions")
    try:
        calendar = xnys(dates[0], dates[-1])
        closes = {day: calendar.session_close(day).to_pydatetime() for day in sessions}
    except OverflowError as exc:
        raise ValueError("Observation sessions outside calendar range") from exc

    index = {day: [] for day in sessions}
    for row in observations:
        if not isinstance(row, dict) or row.keys() != {"date", "received_utc", *_SYMBOLS}:
            raise ValueError("Expected one paired SPY/BIL observation with date and receipt time")
        day = row["date"]
        if not isinstance(day, str) or day not in index:
            raise ValueError("Observation outside the specified sessions")
        if utc(row["received_utc"]) < closes[day]:
            raise ValueError(f"Observation received before the XNYS close on {day}")
        _economics(row)
        index[day].append(_copy(row))
    for day, deliveries in index.items():
        deliveries.sort(key=lambda row: row["received_utc"])
        if any(a["received_utc"] == b["received_utc"] for a, b in pairwise(deliveries)):
            raise ValueError(f"Duplicate receipt time on {day}")
    return index


def snapshot(index, days, as_of_utc):
    """Freeze first receipts and flag any conflicting evidence visible by the cutoff."""
    utc(as_of_utc)
    rows, missing, revisions, evidence = {}, [], [], []
    for day in days:
        visible = []
        for row in index.get(day, ()):
            if row["received_utc"] > as_of_utc:
                break
            visible.append(row)
        if not visible:
            missing.append(day)
            continue
        rows[day] = _copy(visible[0])
        evidence.extend(visible)
        if len(visible) > 1 and len({_economics(row) for row in visible}) > 1:
            revisions.append(day)
    return dict(rows=rows, missing=missing, revisions=revisions, evidence_sha256=digest(json_bytes(evidence)))


def panel(rows, days):
    """Reinvest ex-date cash per new share. The opening close earns no actions."""
    selected = []
    for day in days:
        row = rows.get(day)
        if not isinstance(row, dict) or row.get("date") != day:
            raise ValueError(f"Missing paired observation on {day}")
        selected.append(row)
    validate(list(days), selected)

    result = {}
    with localcontext(Context(prec=65)):
        for symbol in _SYMBOLS:
            series = []
            level = Decimal(1)
            for row in selected:
                terms = row[symbol]
                close = Decimal(terms["close"])
                if series:
                    growth = Decimal(terms["split"]) * (close + Decimal(terms["cash"])) / prior_close
                    level *= growth
                    series.append(dict(terms, date=row["date"], total_index=str(level), total_return=str(growth - 1)))
                else:
                    series.append(dict(date=row["date"], close=terms["close"], cash=None, split=None,
                                       total_index="1", total_return=None))
                prior_close = close
            if len(series) > 1:
                research_engine.validate_rows(series)
            result[symbol] = series
    return result
