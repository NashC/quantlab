"""Quarantine incomplete Marilux deliveries. No promotion to priced snapshots."""

import csv
import json
import re
from bisect import bisect_left, bisect_right
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from itertools import pairwise

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _publish
from quantlab.history_coverage import STARTS, coverage
from quantlab.history_events import _read_evidence
from quantlab.history_sources import _read, inspect_group, member_hashes
from quantlab.records import now

_COLUMNS = ["ex_date", "pay_date", "cash_amount", "split_adjusted_amount", "adjustment_factor", "special"]


def _payments(data, through, calendar, symbol):
    reader = csv.DictReader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != _COLUMNS:
        raise ValueError("Unexpected Marilux dividend CSV headings")
    amounts = {}
    for row in reader:
        ex, pay = date.fromisoformat(row["ex_date"]), date.fromisoformat(row["pay_date"])
        if (None in row or row["ex_date"] != ex.isoformat() or row["pay_date"] != pay.isoformat()
                or ex > pay or not STARTS[symbol] <= ex <= through or not calendar.is_session(ex)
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
    prices = {"raw": {}, "adj": {}}
    for name, data in files.items():
        csv_name = re.fullmatch(r"([A-Z]{3})_dividends\.csv", name)
        if csv_name and csv_name[1] in STARTS:
            symbol = csv_name[1]
            amounts = _payments(data, through, calendar, symbol)
            ledgers[symbol] = amounts
            funds[symbol]["dividends"] = dict(rows=len(amounts), first=min(amounts), last=max(amounts))
            continue
        label = re.fullmatch(r"[A-Za-z_]+_day_(raw|adj)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)\.zip", name)
        if not label or label[3] != through.isoformat():
            raise ValueError("Expected Marilux daily ZIPs ending on the cutoff or ticker dividend CSVs")
        mode = label[1]
        rows, invalid = inspect_group(name, data, mode)
        prices[mode].update(rows)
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
                files={name: digest(data) for name, data in files.items()}), ledgers, prices


def _delivery_files(folder):
    paths = [p for p in _directory(folder).iterdir() if p.name != ".DS_Store"]
    if not 1 <= len(paths) <= len(STARTS) * 3 or sum(p.lstat().st_size for p in paths) > 64 * 1024**2:
        raise ValueError("Expected a nonempty delivery up to 30 files and 64 MiB")
    return {p.name: _read(p) for p in paths}


def stage(home, folder, through):
    files = _delivery_files(folder)
    manifest, _, _ = _build(files, through, now())
    return _publish(home, "inventories", manifest, [files])


def _window_quality(funds, sessions):
    """Count only regular-session rows that also clear the staged bar checks."""
    positions = set(sessions)
    for fund in funds.values():
        paired = positions.copy()
        for mode in ("raw", "adj"):
            span = fund[mode]
            if not span:
                paired.clear()
                continue
            missing = set()
            for gap in span["gaps"]:
                left = bisect_left(sessions, gap["first"])
                right = bisect_right(sessions, gap["last"])
                missing.update(sessions[left:right])
            invalid = positions.intersection(span["invalid_bars"])
            usable = positions - missing - invalid
            paired.intersection_update(usable)
            span.update(window_sessions=len(sessions), window_invalid=len(invalid), window_missing=len(missing),
                        window_usable=len(usable))
        # Two full files can have different bad dates. Never bridge a missing or rejected close.
        fund["window_pairs"] = dict(sessions=len(paired), expected_sessions=len(sessions),
                                    adjacent_returns=sum(a in paired and b in paired for a, b in pairwise(sessions)),
                                    expected_returns=len(sessions) - 1,
                                    first_unpaired=next((d for d in sessions if d not in paired), None))


def _replay(home, key, report):
    """Rebuild a separate delivery and optionally compare overlapping cash records."""
    root = _directory(home / "history")
    original = _blob(root / "inventories", key)
    receipt = json.loads(original)
    if report is not None and receipt["through"] != report["through"]:
        raise ValueError("Inventory and snapshot cutoffs differ")
    files = {name: _blob(root / "objects", sha) for name, sha in receipt["files"].items()}
    rebuilt, ledgers, prices = _build(
        files, date.fromisoformat(receipt["through"]), datetime.fromisoformat(receipt["observed_at_utc"]))
    if json_bytes(rebuilt) != original:
        raise ValueError("Staged history differs from the original delivery")
    return files, rebuilt, ledgers, prices


def _check_independence(ledgers, staged_hashes):
    if any(staged_hashes.intersection((item.sha256, *item.documents))
           for kinds in ledgers.values() for item in kinds.values()):
        raise ValueError("Independent evidence reuses a staged provider file")


def check_staged_sources(home, ledgers, *inventories):
    """Compare issuer documents to every replayed inventory, including renamed ZIP members."""
    root = home / "history"
    for key in inventories:
        files = json.loads(_blob(root / "inventories", key))["files"]
        members = member_hashes((name, _blob(root / "objects", sha)) for name, sha in files.items()
                                if name.lower().endswith(".zip"))
        _check_independence(ledgers, set(files.values()) | members)


def review_inventory(home, key, report=None, evidence=None):
    files, rebuilt, ledgers, _ = _replay(home, key, report)
    baseline = report["current_assessment"] if report is not None else {"provider": "Marilux"}
    sources = _read_evidence(evidence, baseline)
    return _review(key, files, rebuilt, ledgers, report, sources)


def _review(key, files, rebuilt, ledgers, report, sources):
    start, through = max(STARTS.values()), date.fromisoformat(rebuilt["through"])
    sessions = [s.date().isoformat() for s in xnys(start, through).sessions_in_range(start, through)]
    _window_quality(rebuilt["funds"], sessions)
    source, fingerprint, independent = sources
    if report is not None and len(sessions) > 1 and fingerprint != report["independent_events"]["evidence_sha256"]:
        raise ValueError("Independent evidence changed during review")
    rebuilt.update(evidence_sha256=fingerprint, window_first=sessions[0], window_last=sessions[-1])
    staged_hashes = set(rebuilt["files"].values()) | member_hashes(files.items())
    _check_independence(independent, staged_hashes)
    for symbol, amounts in ledgers.items():
        ledger = independent.get(symbol, {}).get("dividends")
        if ledger is None:
            continue
        left = max(1, bisect_left(sessions, ledger.first))
        right = bisect_right(sessions, ledger.through)
        if left >= right:
            continue
        first, last = sessions[left], sessions[right - 1]
        flags = []
        days = sorted(day for day in amounts.keys() | ledger.rows.keys() if first <= day <= last)
        for day in days:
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
            flags=flags, source=source, compared_first=first, compared_through=last,
            requires_review=ledger.review, compared=len(days), matched=len(days) - len(flags),
            missing_provider=sum(f["reason"] == "missing_provider_cash" for f in flags),
            missing_independent=sum(f["reason"] == "missing_independent_cash" for f in flags),
            different_amount=sum(f["reason"] == "cash_amount_difference" for f in flags))
        if ledger.review:
            # A flagged provider receipt affects every match. A separate issuer
            # schedule only makes the ex-dates it supplied provisional.
            provisional = set(ledger.scheduled_dates or days)
            matches = set(days) - {flag["date"] for flag in flags}
            rebuilt["funds"][symbol]["dividends"]["provisional_matches"] = len(matches & provisional)
    return dict(inventory=key, **rebuilt)
