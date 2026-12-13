"""Private reference series. No connection to strategy registration or evaluation."""

import csv
import json
import math
import re
from collections import Counter
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path

from quantlab import factors, fund_flows, treasury, volatility
from quantlab.calendar import NEW_YORK
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _publish
from quantlab.history_sources import _read
from quantlab.records import now


def _summary(rows, observed):
    dates = [r["date"] for r in rows]
    if not dates or sorted(set(dates)) != dates:
        raise ValueError("Expected distinct reference dates in ascending order")
    if date.fromisoformat(dates[-1]) > observed.astimezone(NEW_YORK).date():
        raise ValueError("Reference series contains future data")
    return dict(first=dates[0], last=dates[-1], observations=len(rows))


def _build(kind, series, year, source_url, data, observed):
    if observed.utcoffset() != timedelta(0) or observed > now():
        raise ValueError("Invalid observation timestamp")
    if kind != "treasury" and (year is not None or source_url is not None):
        raise ValueError("Invalid reference source metadata")
    if kind == "treasury":
        url = treasury.url(series, year)
        if source_url is not None and source_url != url:
            raise ValueError("Unexpected Treasury endpoint")
        rows = treasury.parse(series, data)
        if any(date.fromisoformat(r["date"]).year != year for r in rows):
            raise ValueError("Response does not match requested year")
        details = dict(units="annual_percentage_points", requested_year=year)
    elif kind == "flows":
        rows = fund_flows.parse(series, data)
        details = dict(units="USD_and_shares", flow_statuses=dict(Counter(r["flow_status"] for r in rows)))
    elif kind == "factors" and series == "US_daily":
        rows = factors.parse(data)
        details = dict(units="decimal_returns", fields=sorted(set(rows[0]) - {"date"}))
    else:
        raise ValueError("Unknown reference dataset")
    manifest = dict(schema=1, purpose="reference_only", kind=kind, series=series,
                    source_url=source_url, acquisition="https" if source_url else "local_import",
                    observed_at_utc=observed.isoformat(), source_sha256=digest(data),
                    normalized_sha256=digest(json_bytes(rows)), **_summary(rows, observed), **details)
    return manifest, rows


def capture(home, kind, series, data, *, year=None, source_url=None):
    manifest, rows = _build(kind, series, year, source_url, data, now())
    return _publish(home, "references", manifest, [{"original": data, "normalized": json_bytes(rows)}])


def replay(home, key):
    root = _directory(home / "history")
    raw = _blob(root / "references", key)
    m = json.loads(raw)
    data = _blob(root / "objects", m["source_sha256"])
    normalized = _blob(root / "objects", m["normalized_sha256"])
    rebuilt, rows = _build(m["kind"], m["series"], m.get("requested_year"), m["source_url"],
                           data, datetime.fromisoformat(m["observed_at_utc"]))
    if json_bytes(rebuilt) != raw or json_bytes(rows) != normalized:
        raise ValueError("Reference replay differs from original capture")
    return m, rows


def _returns(data):
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, None) != ["date", "total_return"]:
        raise ValueError("Expected date,total_return (daily decimal returns)")
    result = {}
    for fields in reader:
        if len(fields) != 2:
            raise ValueError("Invalid returns CSV width")
        day, value = fields
        if day in result or date.fromisoformat(day).isoformat() != day:
            raise ValueError("Duplicate or invalid return date")
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value):
            raise ValueError("Invalid decimal return")
        result[day] = float(value)
        if not math.isfinite(result[day]) or result[day] < -1:
            raise ValueError("Invalid daily total return")
    if not result:
        raise ValueError("Empty returns CSV")
    return result


def arguments(commands):
    parser = commands.add_parser("reference", help="Import and verify private reference series")
    sub = parser.add_subparsers(dest="dataset", required=True)
    rates = sub.add_parser("treasury", help="Retrieve one year over HTTPS or import local XML")
    rates.add_argument("series", choices=("curve", "bills"))
    rates.add_argument("year", type=int)
    rates.add_argument("--file", type=Path, help="Use local XML without network access")
    flows = sub.add_parser("flows", help="Estimate net creations from a local issuer workbook")
    flows.add_argument("series", choices=fund_flows.SYMBOLS)
    flows.add_argument("file", type=Path)
    vol = sub.add_parser("volatility", help="Inspect an authorized CSV in memory only")
    vol.add_argument("series", choices=volatility.INDICES)
    vol.add_argument("file", type=Path)
    ff = sub.add_parser("factors", help="Import a local US daily factor CSV or ZIP")
    ff.set_defaults(series="US_daily")
    ff.add_argument("file", type=Path)
    check = sub.add_parser("verify", help="Rebuild a private snapshot offline")
    check.add_argument("snapshot")
    fit = sub.add_parser("exposures", help="Fit a verified factor snapshot to daily total returns")
    fit.add_argument("snapshot")
    fit.add_argument("returns", type=Path)


def run(args, home):
    op = args.dataset
    if op == "volatility":
        data = _read(args.file)
        rows = volatility.parse(args.series, data)
        result = dict(series=args.series, units="index_points", archived=False,
                      close_only=sum(row["open"] is None for row in rows), **_summary(rows, now()))
    elif op in ("verify", "exposures"):
        m, rows = replay(home, args.snapshot)
        if op == "verify":
            result = dict(snapshot=args.snapshot, replay="matched", **m)
        else:
            if m["kind"] != "factors":
                raise ValueError("Expected a factor snapshot")
            data = _read(args.returns)
            result = dict(snapshot=args.snapshot, returns_sha256=digest(data), purpose="descriptive_only",
                          **factors.exposures(rows, _returns(data)))
    else:
        url = None
        if op == "treasury" and args.file is None:
            url, data = treasury.fetch(args.series, args.year)
        else:
            data = _read(args.file)
        key, m = capture(home, op, args.series, data, year=getattr(args, "year", None), source_url=url)
        result = dict(snapshot=key, **m)
    print(json_bytes(result).decode(), end="")
