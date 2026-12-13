"""Quarantine incomplete Marilux deliveries. No promotion to priced snapshots."""

import csv
import json
import re
from datetime import date, datetime
from decimal import Decimal
from io import StringIO

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _publish
from quantlab.history_coverage import STARTS, coverage
from quantlab.history_events import _read_evidence
from quantlab.history_sources import _read, inspect_group
from quantlab.records import now

_COLUMNS = ["ex_date", "pay_date", "cash_amount", "split_adjusted_amount", "adjustment_factor", "special"]


def _payments(data, through, calendar):
    reader = csv.DictReader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != _COLUMNS:
        raise ValueError("Unexpected Marilux dividend CSV headings")
    amounts = {}
    for row in reader:
        ex, pay = date.fromisoformat(row["ex_date"]), date.fromisoformat(row["pay_date"])
        if (None in row or row["ex_date"] != ex.isoformat() or row["pay_date"] != pay.isoformat()
                or ex > pay or ex > through or ex.year < 1993 or not calendar.is_session(ex)
                or row["special"] not in ("0", "1") or row["ex_date"] in amounts):
            raise ValueError("Invalid or duplicate Marilux dividend row")
        for key in _COLUMNS[2:5]:
            text = row[key]
            if not text or len(text) > 38 or not re.fullmatch(r"[0-9]*\.?[0-9]+", text) or Decimal(text) <= 0:
                raise ValueError(f"Invalid dividend field {key}")
        if Decimal(row["adjustment_factor"]) > 1:
            raise ValueError("Invalid adjustment factor")
        amounts[row["ex_date"]] = row["cash_amount"]
    if not amounts:
        raise ValueError("Empty dividend file does not establish zero events")
    return amounts


def _build(files, through, observed):
    if not max(STARTS.values()) <= through <= observed.astimezone(NEW_YORK).date() or observed > now():
        raise ValueError("Invalid inventory cutoff or observation time")
    calendar = xnys(date(1993, 1, 1), through)
    if not calendar.is_session(through) or calendar.session_close(through) > observed:
        raise ValueError("Use a completed XNYS session for --through")
    funds = {symbol: dict(raw=None, adj=None, dividends=None) for symbol in STARTS}
    ledgers = {}
    for name, data in files.items():
        csv_name = re.fullmatch(r"([A-Z]{3})_dividends\.csv", name)
        if csv_name and csv_name[1] in STARTS:
            symbol = csv_name[1]
            amounts = _payments(data, through, calendar)
            ledgers[symbol] = amounts
            funds[symbol]["dividends"] = dict(rows=len(amounts), first=min(amounts), last=max(amounts))
            continue
        label = re.fullmatch(r"[A-Za-z_]+_day_(raw|adj)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)\.zip", name)
        if not label or label[3] != through.isoformat():
            raise ValueError("Expected Marilux daily ZIPs ending on the cutoff or ticker dividend CSVs")
        mode = label[1]
        rows, invalid = inspect_group(name, data, mode)
        by_symbol = {}
        for symbol, day in rows:
            if not date.fromisoformat(label[2]) <= date.fromisoformat(day) <= through:
                raise ValueError("Bar outside the declared delivery dates")
            by_symbol.setdefault(symbol, []).append(date.fromisoformat(day))
        for symbol, dates in by_symbol.items():
            if funds[symbol][mode] is not None:
                raise ValueError(f"Repeated {symbol} {mode} delivery")
            span = coverage(symbol, dates, through=through)
            span["invalid_bars"] = sorted(day for ticker, day in invalid if ticker == symbol)
            if span["invalid_bars"]:
                span["status"] = "REVIEW"
            funds[symbol][mode] = span
    return dict(schema=1, purpose="unqualified_delivery", provider="Marilux", through=through.isoformat(),
                observed_at_utc=observed.isoformat(), funds=funds,
                files={name: digest(data) for name, data in files.items()}), ledgers


def stage(home, folder, through):
    paths = [p for p in _directory(folder).iterdir() if p.name != ".DS_Store"]
    if not 1 <= len(paths) <= len(STARTS) * 3 or sum(p.lstat().st_size for p in paths) > 64 * 1024**2:
        raise ValueError("Expected a nonempty delivery up to 30 files and 64 MiB")
    files = {p.name: _read(p) for p in paths}
    manifest, _ = _build(files, through, now())
    return _publish(home, "inventories", manifest, [files])


def review_inventory(home, key, report, evidence=None):
    """Rebuild a separate delivery and optionally compare overlapping cash records."""
    root = _directory(home / "history")
    original = _blob(root / "inventories", key)
    receipt = json.loads(original)
    if receipt["through"] != report["through"]:
        raise ValueError("Inventory and snapshot cutoffs differ")
    files = {name: _blob(root / "objects", sha) for name, sha in receipt["files"].items()}
    rebuilt, ledgers = _build(files, date.fromisoformat(receipt["through"]),
                              datetime.fromisoformat(receipt["observed_at_utc"]))
    if json_bytes(rebuilt) != original:
        raise ValueError("Staged history differs from the original delivery")
    if report["start"] == report["through"]:
        return dict(inventory=key, **rebuilt)
    source, fingerprint, independent = _read_evidence(evidence, report["current_assessment"])
    if fingerprint != report["independent_events"]["evidence_sha256"]:
        raise ValueError("Independent evidence changed during review")
    if any(item.sha256 in receipt["files"].values() for kinds in independent.values() for item in kinds.values()):
        raise ValueError("Independent evidence reuses a staged provider file")
    for symbol, amounts in ledgers.items():
        ledger = independent.get(symbol, {}).get("dividends")
        if ledger is None:
            continue
        first = max(report["start"], ledger.first)
        last = min(report["through"], ledger.through)
        if first > last or last <= report["start"]:
            continue
        flags = []
        for day in sorted(amounts.keys() | ledger.rows.keys()):
            if day <= report["start"] or not first <= day <= last:
                continue
            if day not in amounts:
                reason = "missing_provider_cash"
            elif day not in ledger.rows:
                reason = "missing_independent_cash"
            elif Decimal(amounts[day]) != Decimal(ledger.rows[day]):
                reason = "cash_amount_difference"
            else:
                continue
            flags.append(dict(date=day, reason=reason, reported=amounts.get(day), independent=ledger.rows.get(day)))
        rebuilt["funds"][symbol]["dividends"].update(
            flags=flags, source=source, compared_first=first, compared_through=last)
    return dict(inventory=key, **rebuilt)
