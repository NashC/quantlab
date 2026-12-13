"""US daily Fama–French reference files and descriptive excess-return regressions."""

import csv
import io
import math
import re
import zlib
from datetime import date
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

import numpy as np

from quantlab.calendar import xnys

_FF3 = ("Mkt-RF", "SMB", "HML")
_FF5 = (*_FF3, "RMW", "CMA")
_MEMBERS = {
    "f-f_research_data_factors_daily.csv": _FF3,
    "f-f_research_data_5_factors_2x3_daily.csv": _FF5,
}
_LIMIT = 4 * 1024 * 1024


def _unpack(data: bytes) -> tuple[bytes, tuple[str, ...] | None]:
    if not 0 < len(data) <= _LIMIT:
        raise ValueError("Expected a daily factor file up to 4 MiB")
    if not data.startswith(b"PK"):
        return data, None
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            if len(archive.infolist()) != 1:
                raise ValueError("Expected a single US daily factor CSV")
            member = archive.infolist()[0]
            model = _MEMBERS.get(member.orig_filename.lower())
            if (model is None or member.file_size > _LIMIT or member.flag_bits & 1
                    or member.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                raise ValueError("Unexpected daily factor ZIP member")
            return archive.read(member), model
    except (BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
        raise ValueError("Unreadable factor ZIP") from exc


def _percent(value: str) -> float:
    if not re.fullmatch(r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,8})?", value):
        raise ValueError("Expected a numeric daily factor percentage")
    percent = float(value)
    if percent in (-99.99, -999) or abs(percent) >= 100:
        raise ValueError("Missing or implausible daily factor percentage")
    return percent / 100


def parse(data: bytes) -> list[dict]:
    """Read a US daily CSV or its original ZIP. Return decimal simple returns."""
    return read_daily(data)[0]


def read_daily(data: bytes) -> tuple[list[dict], str | None]:
    """Return rows and the source CRSP vintage month when specified."""
    body, expected = _unpack(data)
    vintage = None
    lines = body.decode("utf-8-sig").strip().splitlines()
    # Weekly three-factor files use the same column names and eight-digit dates.
    if lines and lines[0].startswith("This file was created"):
        if (len(lines) < 5 or "CRSP" not in lines[0] or "simple daily rate" not in lines[1]
                or "TBill" not in lines[2] or lines[3].strip()):
            raise ValueError("Expected the US daily CRSP factor preamble")
        match = re.search(r"\b([0-9]{4})([0-9]{2}) CRSP database", lines[0])
        if match:
            vintage = date(int(match[1]), int(match[2]), 1).isoformat()[:7]
        elif "by using the" in lines[0]:
            raise ValueError("Unrecognized CRSP database vintage")
        lines = lines[4:]
    if lines and re.fullmatch(r"Copyright \d{4} Eugene F\. Fama and Kenneth R\. French", lines[-1]):
        lines.pop()
    try:
        reader = csv.reader(lines, strict=True)
        header = tuple(item.strip() for item in next(reader, []))
        factors = header[1:-1]
        if (factors not in (_FF3, _FF5) or header != ("", *factors, "RF")
                or expected is not None and expected != factors):
            raise ValueError("Expected US daily three- or five-factor columns")
        rows = []
        for cells in reader:
            if not cells:
                continue
            if len(cells) != len(header) or not re.fullmatch(r"[0-9]{8}", cells[0]):
                raise ValueError("Expected one YYYYMMDD daily factor row")
            stamp = cells[0]
            day = _day(f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}").isoformat()
            if rows and day <= rows[-1]["date"]:
                raise ValueError("Factor dates must increase strictly")
            values = {name: _percent(v.strip()) for name, v in zip(header[1:], cells[1:], strict=True)}
            rows.append({"date": day, **values})
    except csv.Error as exc:
        raise ValueError("Malformed daily factor CSV") from exc
    if not rows:
        raise ValueError("No daily factor observations")
    first = "1963-07-01" if factors == _FF5 else "1926-07-01"
    if rows[0]["date"] < first or (vintage and rows[-1]["date"][:7] > vintage):
        raise ValueError("Observations outside model history or source vintage")
    days = [date.fromisoformat(r["date"]) for r in rows]
    # Earlier US markets also traded Saturdays. Avoid applying today's schedule there.
    if any(d.weekday() == 6 or (d.year >= 1963 and d.weekday() == 5) for d in days):
        raise ValueError("Unexpected factor observation on a weekend")
    adjacent = sum((b - a).days == 1 for a, b in zip(days, days[1:]))
    if len(days) >= 5 and adjacent * 2 < len(days) - 1:
        raise ValueError("Factor observations do not appear daily")
    return rows, vintage


def _day(key: str) -> date:
    if not isinstance(key, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", key):
        raise ValueError("Expected ISO daily dates")
    day = date.fromisoformat(key)
    if not 1926 <= day.year <= 2100:
        raise ValueError("Unsupported factor calendar range")
    return day


def exposures(rows: list[dict], returns: dict[str, float]) -> dict:
    """Fit excess total returns against one complete dated US factor model."""
    if not rows or not returns or not isinstance(rows[0], dict):
        raise ValueError("A factor history and total returns are required")
    factors = _FF5 if "RMW" in rows[0] else _FF3
    columns = {"date", *factors, "RF"}
    history = {}
    for row in rows:
        if not isinstance(row, dict) or row.keys() != columns:
            raise ValueError("Mixed or incomplete factor models")
        day = _day(row["date"])
        if day in history:
            raise ValueError("Duplicate factor date")
        if any(type(x) not in (float, int) or not -1 < x < 1 for x in (row[k] for k in (*factors, "RF"))):
            raise ValueError("Expected finite decimal factor returns")
        history[day] = row
    sample = {_day(k): v for k, v in returns.items()}
    if any(type(v) not in (int, float) or not -1 <= v <= 1 for v in sample.values()):
        raise ValueError("Expected finite decimal daily total returns in [-1, 1]")
    first, last = min(sample), max(sample)
    days = [s.date() for s in xnys(first, last).sessions_in_range(first, last)]
    expected = set(days)
    for name, dates in (("return", set(sample)), ("factor", {d for d in history if first <= d <= last})):
        if dates != expected:
            missing, extra = expected - dates, dates - expected
            raise ValueError(f"Invalid {name} dates for XNYS: missing {len(missing)}, extra {len(extra)}, "
                             f"first mismatch {min(missing | extra)}")
    df = len(days) - len(factors) - 1
    if df <= 0:
        raise ValueError("A positive residual degree of freedom is required")

    x = np.array([[1.0, *(history[d][k] for k in factors)] for d in days])
    y = np.array([sample[d] - history[d]["RF"] for d in days])
    try:
        with np.errstate(all="raise"):
            coef, _, rank, singular = np.linalg.lstsq(x, y, rcond=None)
            if rank != x.shape[1] or singular[0] / singular[-1] > 1e10:
                raise ValueError("Singular or ill-conditioned factor design")
            error = y - x @ coef
            sse = float(error @ error)
            centered = y - y.mean()
            sst = float(centered @ centered)
            # Subtracting RF from rounded total returns can leave tiny noise
            # in otherwise constant excess returns. Avoid a spurious fit score.
            constant = np.ptp(y) <= 8 * np.finfo(float).eps * max(
                max(abs(sample[d]), abs(history[d]["RF"])) for d in days
            )
            if not (np.isfinite(coef).all() and math.isfinite(sse) and math.isfinite(sst)):
                raise ValueError("Non-finite factor regression")
    except (FloatingPointError, np.linalg.LinAlgError) as exc:
        raise ValueError("Unstable factor regression") from exc
    r2 = None if sst == 0 or constant else 1 - sse / sst
    return {
        "model": f"FF{len(factors)}", "start": first.isoformat(), "end": last.isoformat(),
        "observations": len(days), "residual_df": df, "alpha_daily": float(coef[0]),
        "betas": dict(zip(factors, coef[1:].tolist(), strict=True)),
        "r_squared": r2,
        "adjusted_r_squared": None if r2 is None else 1 - (1 - r2) * (len(days) - 1) / df,
        "condition_number": float(singular[0] / singular[-1]),
        "residual_std_daily": math.sqrt(sse / df),
    }
