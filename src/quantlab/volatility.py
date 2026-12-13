"""Read an authorized local volatility index CSV in memory. No HTTP or archive."""

import csv
import re
from datetime import date, datetime
from io import StringIO

INDICES = ("VIX", "VIX9D", "VVIX", "GVZ", "OVX", "VXEEM", "VXAPL", "VXAZN", "VIX3M", "VIX6M")
_OHLC = ["DATE", "OPEN", "HIGH", "LOW", "CLOSE"]


def _level(value):
    if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,12})?", value.strip()):
        raise ValueError("Invalid volatility index level")
    return float(value)


def parse(index: str, data: bytes) -> list[dict]:
    """Index points, never returns. Generic OHLC headers require a caller-supplied identity."""
    if index not in INDICES or len(data) > 8 * 1024**2:
        raise ValueError("Unsupported volatility index or oversized file")
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = [v.strip().upper() for v in next(reader, [])]
    ohlc = header == _OHLC
    if not ohlc and header not in (["DATE", index], ["DATE", "CLOSE"]):
        raise ValueError("Unexpected or mismatched volatility CSV header")
    rows = {}
    for fields in reader:
        if len(fields) != len(header):
            raise ValueError(f"Invalid volatility CSV width at line {reader.line_num}")
        raw = fields[0].strip()
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", raw):
            day = datetime.strptime(raw, "%m/%d/%Y").date()
        elif re.fullmatch(r"\d{4}-\d\d-\d\d", raw):
            day = date.fromisoformat(raw)
        else:
            raise ValueError("Unexpected volatility date format")
        if day in rows or day.weekday() >= 5 or day.year < 1990:
            raise ValueError("Duplicate or invalid index observation date")
        close = _level(fields[-1])
        if close <= 0:
            raise ValueError("Expected a positive index close")
        opening = high = low = None
        if ohlc and any(v.strip() for v in fields[1:4]):
            opening, high, low = map(_level, fields[1:4])
            if opening == high == low == 0:
                opening = high = low = None
            elif not (0 < low <= min(opening, close) <= max(opening, close) <= high):
                raise ValueError("Inconsistent volatility OHLC levels")
        rows[day] = dict(date=day.isoformat(), index=index, open=opening, high=high, low=low, close=close)
    if not rows:
        raise ValueError("Empty volatility series")
    return [rows[d] for d in sorted(rows)]
