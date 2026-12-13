"""Offline ALFRED real-time periods and point-in-time macro indicators."""

import argparse
import csv
import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Context, Decimal, localcontext
from io import StringIO
from pathlib import Path
from zoneinfo import ZoneInfo

from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _publish
from quantlab.history_sources import _read
from quantlab.records import now

AA = "RIFSPPNAAD90NB"
A2 = "RIFSPPNA2P2D90NB"
SERIES = {
    "CPIAUCSL": ("monthly", "seasonally_adjusted_index"),
    "UNRATE": ("monthly", "seasonally_adjusted_percent"),
    AA: ("daily", "percent"),
    A2: ("daily", "percent"),
}
CENTRAL = ZoneInfo("America/Chicago")
DAY = timedelta(days=1)


def _date(text):
    day = date.fromisoformat(text)
    if day.isoformat() != text:
        raise ValueError("Expected YYYY-MM-DD")
    return day


def _value(series, text):
    if text == ".":
        return None
    if not re.fullmatch(r"-?[0-9]{1,8}(?:\.[0-9]{1,12})?", text):
        raise ValueError(f"Invalid {series} value")
    number = Decimal(text)
    if ((series == "CPIAUCSL" and number <= 0)
            or (series == "UNRATE" and not 0 <= number <= 100)):
        raise ValueError(f"Out-of-range {series} level")
    return text


def parse(series, data, observed_day):
    """Parse the unzipped tab-delimited ALFRED data file, preserving holes."""
    if series not in SERIES or not data or len(data) > 32 * 1024 * 1024:
        raise ValueError("Unsupported series or invalid ALFRED file size")
    monthly = SERIES[series][0] == "monthly"
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True)
    if next(reader, None) != ["observation_date", series, "realtime_start_date", "realtime_end_date"]:
        raise ValueError(f"Expected {series} ALFRED real-time period header")
    rows = []
    for fields in reader:
        if len(fields) != 4:
            raise ValueError("Expected four ALFRED columns")
        label, text, first, last = fields
        period, start = _date(label), _date(first)
        end = None if last == "." else _date(last)
        if period.year < 1900:
            raise ValueError("Observation predates these macro series")
        if monthly and (period.day != 1 or (period.year, period.month) == (start.year, start.month)):
            raise ValueError("Expected a completed monthly observation labeled on day one")
        if not period <= start <= observed_day or end is not None and not start <= end <= observed_day:
            raise ValueError("Invalid or future ALFRED real-time period")
        rows.append(dict(date=label, value=_value(series, text), start=first, end=None if end is None else last))
    if not any(row["value"] is not None for row in rows):
        raise ValueError("ALFRED input has no numeric observations")
    rows.sort(key=lambda r: (r["date"], r["start"]))
    for previous, current in zip(rows, rows[1:]):
        if current["date"] == previous["date"] and (
                previous["end"] is None or current["start"] <= previous["end"]):
            raise ValueError("Overlapping or duplicate ALFRED real-time periods")
    return rows


def _build(series, data, through, observed):
    if observed.utcoffset() != timedelta(0) or observed > now():
        raise ValueError("Invalid local observation timestamp")
    today = observed.astimezone(CENTRAL).date()
    rows = parse(series, data, today)
    if type(through) is not date or through > today or max(r["start"] for r in rows) > through.isoformat():
        raise ValueError("Expected last requested vintage between final real-time start and local import")
    dates = {r["date"] for r in rows}
    frequency, units = SERIES[series]
    manifest = dict(schema=1, purpose="macro_reference_only", acquisition="local_alfred_tsv",
                    series=series, frequency=frequency, units=units, observed_at_utc=observed.isoformat(),
                    declared_vintage_through=through.isoformat(), observations=len(dates), periods=len(rows),
                    missing_periods=sum(r["value"] is None for r in rows), source_sha256=digest(data),
                    normalized_sha256=digest(json_bytes(rows)))
    return manifest, rows


def capture(home, series, data, *, through):
    manifest, rows = _build(series, data, through, now())
    return _publish(home, "macro", manifest, [{"original": data, "normalized": json_bytes(rows)}])


def replay(home, key):
    root = _directory(home / "history")
    original = _blob(root / "macro", key)
    m = json.loads(original)
    data = _blob(root / "objects", m["source_sha256"])
    normalized = _blob(root / "objects", m["normalized_sha256"])
    rebuilt, rows = _build(m["series"], data, _date(m["declared_vintage_through"]),
                           datetime.fromisoformat(m["observed_at_utc"]))
    if json_bytes(rebuilt) != original or json_bytes(rows) != normalized:
        raise ValueError("Macro replay differs from original capture")
    return m, rows


def _visible(rows, vintage):
    # A later release must never leak a future expiry, a future value, or
    # the existence of an observation that has not yet been published.
    seen = {}
    for row in rows:
        if row["start"] > vintage:
            continue
        if row["end"] is not None and row["end"] < vintage:
            seen[row["date"]] = dict(value=None, start=None, status="expired")
        else:
            seen[row["date"]] = dict(value=row["value"], start=row["start"],
                                    status="missing" if row["value"] is None else "reported")
    return seen


def _indicators(series):
    panels = {}
    if "CPIAUCSL" in series:
        cpi = series["CPIAUCSL"]
        inflation = {}
        for day, row in cpi.items():
            month = _date(day)
            prior = month.replace(year=month.year - 1).isoformat()
            base = cpi.get(prior, {}).get("value")
            inflation[day] = (None if row["value"] is None or base is None else
                              str((Decimal(row["value"]) / Decimal(base) - 1) * 100))
        panels["cpi_yoy_percent"] = inflation
    if "UNRATE" in series:
        panels["unemployment_percent"] = {d: r["value"] for d, r in series["UNRATE"].items()}
    if AA in series and A2 in series:
        spread = {}
        for day in sorted(series[AA].keys() | series[A2].keys()):
            low, high = (series[s].get(day, {}).get("value") for s in (A2, AA))
            spread[day] = None if None in (low, high) else str((Decimal(low) - Decimal(high)) * 100)
        panels["nonfinancial_cp_90d_a2p2_minus_aa_bp"] = spread
    return panels


def _panel(captures, at, *, local_only, history):
    if at.utcoffset() is None or at > now():
        raise ValueError("Use an offset-aware decision timestamp no later than now")
    vintage = (at.astimezone(CENTRAL).date() - DAY).isoformat()
    series = {}
    for m, rows in captures:
        name = m["series"]
        if name in series:
            raise ValueError(f"Choose only one snapshot for {name}")
        if vintage > m["declared_vintage_through"]:
            raise ValueError(f"{name} vintage beyond declared export horizon")
        if local_only and datetime.fromisoformat(m["observed_at_utc"]) > at:
            raise ValueError(f"{name} was not yet captured locally")
        series[name] = _visible(rows, vintage)
    with localcontext(Context(prec=28)):
        indicators = _indicators(series)
    summary = {}
    for name, values in indicators.items():
        label = max(values, default=None)
        latest = max((d for d, value in values.items() if value is not None), default=None)
        age = (_date(vintage) - _date(latest)).days if latest else None
        summary[name] = dict(date=label, value=values.get(label), rows=len(values),
                             last_available_date=latest, observation_age_days=age,
                             unavailable=sum(v is None for v in values.values()))
    result = dict(at_utc=at.astimezone(UTC).isoformat(), vintage=vintage,
                  basis="local_capture" if local_only else "historical_reconstruction",
                  summary=summary)
    if history:
        result.update(observations=series, indicators=indicators)
    return result


def _changes(before, after):
    """Compare reported levels across vintages without classifying holes as revisions."""
    result = {}
    for name, current in after["observations"].items():
        previous = before["observations"][name]
        changes = []
        for day, new in current.items():
            old = previous.get(day)
            if old is None:
                kind = "added"
            elif old["status"] != new["status"]:
                kind = "restored" if new["value"] is not None else "unavailable"
            elif old["value"] is not None and Decimal(new["value"]) != Decimal(old["value"]):
                kind = "revised"
            else:
                continue
            changes.append(dict(date=day, kind=kind, previous=old, current=new))
        result[name] = changes
    # Recompute both indicator panels before differencing. Revising last
    # year's CPI can move this year's inflation even if its CPI is unchanged.
    indicators = {}
    for name, current in after["indicators"].items():
        previous = before["indicators"][name]
        rows = []
        for day, value in current.items():
            old = previous.get(day)
            if day not in previous:
                kind = "added" if value is not None else "unavailable"
            elif old is None and value is not None:
                kind = "restored"
            elif old is not None and value is None:
                kind = "unavailable"
            elif old is not None and Decimal(old) != Decimal(value):
                kind = "revised"
            else:
                continue
            with localcontext(Context(prec=50)):
                delta = None if old is None or value is None else str(Decimal(value) - Decimal(old))
            rows.append(dict(date=day, kind=kind, previous=old, current=value, change=delta))
        indicators[name] = rows
    return dict(since_utc=before["at_utc"], since_vintage=before["vintage"], series=result, indicators=indicators)


def as_of(home, keys, at, *, local_only=False, history=False, since=None):
    """Use one verified snapshot per supplied series and the preceding Central day."""
    keys = sorted(keys)
    if not 1 <= len(keys) <= len(SERIES):
        raise ValueError("Supply one to four macro snapshots")
    captures = [replay(home, key) for key in keys]
    result = _panel(captures, at, local_only=local_only, history=history or since is not None)
    result["snapshots"] = {m["series"]: key for key, (m, _) in zip(keys, captures)}
    if since is not None:
        if since.utcoffset() is None or since >= at:
            raise ValueError("Use an earlier offset-aware timestamp for --since")
        before = _panel(captures, since, local_only=local_only, history=True)
        result["changes"] = _changes(before, result)
        if not history:
            del result["observations"], result["indicators"]
    return result


def demo():
    """Two successive decisions on invented data with a revised CPI denominator."""
    samples = {
        "CPIAUCSL": [
            ("2023-01-01", "100", "2023-02-10", "2024-02-13"),
            ("2023-01-01", "101", "2024-02-14", "."),
            ("2024-01-01", "103", "2024-02-12", "."),
        ],
        "UNRATE": [("2024-01-01", "4.1", "2024-02-05", ".")],
        A2: [("2024-02-12", "5.28", "2024-02-13", ".")],
        AA: [("2024-02-12", "5.02", "2024-02-13", ".")],
    }
    captures = []
    for name, rows in samples.items():
        header = ("observation_date", name, "realtime_start_date", "realtime_end_date")
        data = "".join("\t".join(row) + "\n" for row in [header, *rows]).encode()
        captures.append(_build(name, data, date(2024, 2, 15), datetime(2024, 2, 16, 12, tzinfo=UTC)))
    return dict(synthetic=True, decisions=[
        _panel(captures, datetime(2024, 2, day, 18, tzinfo=UTC), local_only=False, history=False)
        for day in (14, 15)
    ])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("demo")
    save = commands.add_parser("import")
    save.add_argument("series", choices=SERIES)
    save.add_argument("file", type=Path)
    save.add_argument("--through", type=_date, required=True, help="Last requested ALFRED vintage")
    commands.add_parser("verify").add_argument("snapshot")
    view = commands.add_parser("as-of")
    view.add_argument("snapshots", nargs="+")
    view.add_argument("--at", type=datetime.fromisoformat, required=True)
    view.add_argument("--local-only", action="store_true", help="Also require receipt by decision time")
    view.add_argument("--history", action="store_true", help="Include all visible rows and indicator series")
    view.add_argument("--since", type=datetime.fromisoformat, help="Compare with an earlier decision timestamp")
    args = parser.parse_args(argv)
    try:
        if args.operation == "demo":
            result = demo()
        else:
            from quantlab.cli import _archive

            home = _archive()
            if args.operation == "import":
                key, m = capture(home, args.series, _read(args.file), through=args.through)
                result = dict(snapshot=key, **m)
            elif args.operation == "verify":
                m, _ = replay(home, args.snapshot)
                result = dict(snapshot=args.snapshot, replay="matched", **m)
            else:
                result = as_of(home, args.snapshots, args.at, local_only=args.local_only,
                               history=args.history, since=args.since)
    except (ValueError, OSError, csv.Error, OverflowError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json_bytes(result).decode(), end="")


if __name__ == "__main__":
    main()
