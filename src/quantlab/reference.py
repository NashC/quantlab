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


def _build(kind, series, year, source_url, data, observed, *, schema=2):
    if type(schema) is not int or schema not in (1, 2):
        raise ValueError("Unsupported reference snapshot schema")
    if observed.utcoffset() != timedelta(0) or observed > now():
        raise ValueError("Invalid observation timestamp")
    if kind != "treasury" and (year is not None or source_url is not None):
        raise ValueError("Invalid reference source metadata")
    if kind == "treasury":
        url = treasury.url(series, year)
        if source_url is not None and source_url != url:
            raise ValueError("Unexpected Treasury endpoint")
        rows = treasury.parse(series, data, legacy=schema == 1)
        if any(date.fromisoformat(r["date"]).year != year for r in rows):
            raise ValueError("Response does not match requested year")
        details = dict(units="annual_percentage_points", requested_year=year)
        if schema == 2:
            details.update(treasury.quality(rows))
    elif kind == "flows":
        rows = fund_flows.parse(series, data)
        details = dict(units="USD_and_shares", flow_statuses=dict(Counter(r["flow_status"] for r in rows)))
    elif kind == "factors" and series == "US_daily":
        rows, vintage = factors.read_daily(data)
        details = dict(units="decimal_returns", fields=sorted(set(rows[0]) - {"date"}))
        if schema == 2:
            if vintage and vintage > observed.astimezone(NEW_YORK).strftime("%Y-%m"):
                raise ValueError("CRSP vintage postdates local observation")
            details.update(crsp_vintage=vintage, model="FF5" if "RMW" in rows[0] else "FF3")
    else:
        raise ValueError("Unknown reference dataset")
    manifest = dict(schema=schema, purpose="reference_only", kind=kind, series=series,
                    source_url=source_url, acquisition="https" if source_url else "local_import",
                    observed_at_utc=observed.isoformat(), source_sha256=digest(data),
                    normalized_sha256=digest(json_bytes(rows)), **_summary(rows, observed), **details)
    return manifest, rows


def capture(home, kind, series, data, *, year=None):
    """Only a direct Treasury request may claim HTTPS provenance."""
    source_url = None
    if data is None:
        if kind != "treasury":
            raise ValueError("A local source is required")
        source_url, data = treasury.fetch(series, year)
    manifest, rows = _build(kind, series, year, source_url, data, now())
    return _publish(home, "references", manifest, [{"original": data, "normalized": json_bytes(rows)}])


def replay(home, key):
    root = _directory(home / "history")
    raw = _blob(root / "references", key)
    m = json.loads(raw)
    data = _blob(root / "objects", m["source_sha256"])
    normalized = _blob(root / "objects", m["normalized_sha256"])
    rebuilt, rows = _build(m["kind"], m["series"], m.get("requested_year"), m["source_url"],
                           data, datetime.fromisoformat(m["observed_at_utc"]), schema=m["schema"])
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
    review = sub.add_parser("flow-review", help="Explain withheld issuer flow estimates by date")
    review.add_argument("snapshot")
    review.add_argument("--baseline", type=date.fromisoformat, help="Opening close, excluded from interval counts")
    review.add_argument("--through", type=date.fromisoformat, help="Inclusive cutoff for the bounded review")
    summary = sub.add_parser("flow-summary", help="Sum estimated net issuance only over complete XNYS intervals")
    summary.add_argument("snapshot")
    summary.add_argument("--start", type=date.fromisoformat, required=True)
    summary.add_argument("--end", type=date.fromisoformat, required=True)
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
        rows = volatility.parse(args.series, data, filename=args.file.name)
        result = dict(series=args.series, units="index_points", archived=False,
                      **_summary(rows, now()), **volatility.coverage(rows))
    elif op in ("verify", "exposures", "flow-summary", "flow-review"):
        m, rows = replay(home, args.snapshot)
        if op == "verify":
            result = dict(snapshot=args.snapshot, replay="matched", **m)
        elif op in ("flow-review", "flow-summary"):
            if m["kind"] != "flows":
                raise ValueError("Expected an issuer flow snapshot")
            if op == "flow-review":
                from quantlab.flow_review import review

                details = review(rows, baseline=args.baseline, through=args.through)
            else:
                details = dict(symbol=m["series"], **fund_flows.summarize(rows, args.start, args.end))
            result = dict(snapshot=args.snapshot, purpose="descriptive_only", **details)
        else:
            if m["kind"] != "factors":
                raise ValueError("Expected a factor snapshot")
            data = _read(args.returns)
            result = dict(snapshot=args.snapshot, returns_sha256=digest(data), purpose="descriptive_only",
                          **factors.exposures(rows, _returns(data)))
    else:
        data = None if args.file is None else _read(args.file)
        key, m = capture(home, op, args.series, data, year=getattr(args, "year", None))
        result = dict(snapshot=key, **m)
    print(json_bytes(result).decode(), end="")
