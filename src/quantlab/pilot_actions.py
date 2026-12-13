"""Investigate pilot payment conflicts and partition independent split support offline."""

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from quantlab.action_accounting import _dates, _timing, _workbook_date
from quantlab.action_evidence import _audit
from quantlab.action_review import _documents
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, verify
from quantlab.history_events import _cash_gaps, _check_action_window, _ledger, _read_evidence
from quantlab.history_sources import _json, _number

_PILOT = ("BIL", "IEF", "SPY")


def _notes(raw):
    """A transcription is a secondary lead only, never an independent ledger."""
    if raw is None:
        return {}
    if len(raw) > 65536:
        raise ValueError("Expected small Marilux payment notes")
    notes = _json(raw)
    if not isinstance(notes, dict) or not notes or notes.keys() - set(_PILOT):
        raise ValueError("Expected a mapping of pilot tickers")
    for entries in notes.values():
        if not isinstance(entries, dict) or not entries:
            raise ValueError("Expected notes by ex-date")
        for ex, item in entries.items():
            if (not isinstance(item, dict) or item.keys() != {"paid", "cash"}
                    or not all(isinstance(v, str) for v in item.values())
                    or not re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,16})?", item["cash"])
                    or Decimal(item["cash"]) <= 0
                    or date.fromisoformat(ex).isoformat() != ex
                    or date.fromisoformat(item["paid"]).isoformat() != item["paid"]
                    or item["paid"] < ex):
                raise ValueError("Expected payable dates and positive original per-share cash")
    return notes


def _workbook_rows(data):
    """Read peer context only after the original cash and payable columns were verified."""
    with ZipFile(BytesIO(data)) as book:
        strings = ["".join(x.itertext()) for x in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        rows = ET.fromstring(book.read("xl/worksheets/sheet1.xml")).find("{*}sheetData")
    result = {}
    for row in rows[1:]:
        cells = {}
        for cell in row:
            col = re.sub(r"[0-9]+$", "", cell.get("r", ""))
            if col not in ("B", "D", "E", "F", "J"):
                continue
            if cell.find("{*}f") is not None:
                raise ValueError("Expected original payment context without formulas")
            value = cell.findtext("{*}v")
            if cell.get("t") == "s":
                value = strings[int(value)]
            cells[col] = value
        symbol = cells.get("B")
        ex, record, paid = (_workbook_date(cells.get(col), False) for col in "DEF")
        if symbol and ex:
            result.setdefault(ex, []).append((symbol, record, paid, cells.get("J")))
    return result


def _context(rows, symbol, day, paid):
    target = next(item for item in rows[day] if item[0] == symbol)
    _, record, payment, frequency = target
    if payment != paid:
        raise ValueError("Payment context disagrees with the original payable date")
    peers = {item[0] for item in rows[day] if item[1:] == target[1:]}
    prior = max((d for d in rows if d < day and any(item[0] == symbol for item in rows[d])), default=None)
    return dict(issuer_record=record, record_before_ex=record < day if record else None,
                matching_funds_including_self=len(peers) if record and payment and frequency else None,
                repeated_from_previous_ex=prior if prior and record and payment and target in rows[prior] else None)


def _payments(symbol, first, through, ledger, provider, files, notes, cache):
    cash = {d: amount for d, amount in ledger.rows.items() if first <= d <= through}
    rows = {}
    for row in provider:
        day = row["date"]
        if first <= day <= through:
            if day in rows:
                raise ValueError(f"Duplicate {symbol} dividend on {day}")
            rows[day] = row
    # Use original ex-date units. Split-adjusted amounts are not comparable here.
    differences = {}
    for day in sorted(cash.keys() & rows.keys()):
        amount = _number(rows[day]["unadjustedValue"])
        if Decimal(cash[day]) != Decimal(amount):
            differences[day] = dict(issuer=cash[day], provider=amount)
    matched, issues = _timing(cash, _dates(files, symbol, cache),
                              {d: row.get("paymentDate") for d, row in rows.items()})
    if notes.keys() - issues.keys():
        raise ValueError("Supply secondary notes only for current payment issues")
    meta = _json(files["evidence.json"])["funds"][symbol]["dividends"]
    for day, issue in issues.items():
        issue.update(cash=cash[day], provider_record=rows.get(day, {}).get("recordDate"))
        if symbol in ("SPY", "BIL"):
            period = next(p for p in meta.get("periods", [meta]) if p["first"] <= day <= p["through"])
            name = period["file"]
            if name.lower().endswith(".xlsx"):
                key = ("peers", name)
                if key not in cache:
                    cache[key] = _workbook_rows(files[name])
                issue.update(_context(cache[key], symbol, day, issue["issuer"]))
        if day in notes:
            note = notes[day]
            same = Decimal(note["cash"]) == Decimal(cash[day])
            supports = [side for side in ("issuer", "provider") if same and note["paid"] == issue[side]]
            issue["secondary"] = dict(**note, matches_original_cash=same, supports=supports,
                                      url=f"https://marilux.dev/en/data/{symbol}/dividends")
    return dict(issues=issues, matched=len(matched), provider_only=sorted(rows.keys() - cash.keys()),
                issuer_only=sorted(cash.keys() - rows.keys()), amount_differences=differences,
                cash_gaps=list(_cash_gaps(symbol, first, sorted(cash), through)),
                issuer_window_complete=ledger.first <= first and through <= ledger.through
                and not ledger.provisional(first, through))


def _splits(symbol, days, issuer, provider, key, receipt):
    """Never use the price vendor as its own witness, even on empty response days."""
    inputs = {key: ("issuer", {symbol: issuer}), receipt: ("EODHD", {symbol: {"splits": provider}})}
    independent = _audit(symbol, "splits", days, {key: inputs[key]})
    both = _audit(symbol, "splits", days, inputs)
    conflicts = both["conflicts"]
    missing = sum(row["sessions"] for row in independent["unverified"])
    return dict(expected_sessions=len(days), unsupported_sessions=missing,
                issuer_events=independent["split_events"], issuer_no_split=independent["no_split_ranges"],
                issuer_unverified=independent["unverified"], conflicts=conflicts,
                provider_report=both["sources"][receipt],
                provider_records={d: v for d, v in provider.rows.items()
                                  if days[0].isoformat() <= d <= days[-1].isoformat()})


def audit(home, snapshot, issuer, *, start, through, marilux=None):
    notes = _notes(marilux)
    manifest = verify(home, snapshot, current=True)
    if manifest["provider"] != "EODHD":
        raise ValueError("Expected an EODHD pilot snapshot")
    if not date(1993, 1, 1) <= start < through <= date.fromisoformat(manifest["through"]):
        raise ValueError("Expected two ordered closes in the pilot")
    sessions = [s.date() for s in xnys(start, through).sessions_in_range(start, through)]
    if len(sessions) < 2 or sessions[0] != start or sessions[-1] != through:
        raise ValueError("Expected XNYS endpoints")
    objects = home / "history" / "objects"
    panels = _json(_blob(objects, manifest["normalized_sha256"]))
    source, key, ledgers = _read_evidence(issuer, manifest)
    if source != "issuer" or any(s not in panels or "dividends" not in ledgers.get(s, {}) for s in _PILOT):
        raise ValueError("Need pilot prices and issuer cash records for BIL, IEF and SPY")
    files = _documents(issuer, source, key)
    cache, funds = {}, {}
    for symbol in _PILOT:
        panel = panels[symbol]
        if (panel["actions"] != "EODHD reported" or panel["bars"][0]["date"] > start.isoformat()
                or panel["bars"][-1]["date"] < through.isoformat()):
            raise ValueError(f"Missing full EODHD price and action windows for {symbol}")
        links = next(g["files"] for g in manifest["sources"] if symbol in g["symbols"])
        receipt = _json(_blob(objects, links["receipt.json"]))
        _check_action_window(symbol, panel, receipt)
        flags = manifest["funds"][symbol]["evidence"]
        provider = _ledger(receipt["files"][f"{symbol}-splits.json"], panel["splits"], "splits",
                           bool(flags["flagged_responses"] or flags["receipt_review"]))
        splits = _splits(symbol, sessions[1:], ledgers[symbol], provider, key, links["receipt.json"])
        raw = _json(_blob(objects, links[f"{symbol}-div.json"]))
        payments = _payments(symbol, sessions[1].isoformat(), through.isoformat(), ledgers[symbol]["dividends"],
                             raw, files, notes.get(symbol, {}), cache)
        funds[symbol] = dict(payments=payments, splits=splits, receipt_sha256=links["receipt.json"],
                             provider_flags=flags)
    summary, status = summarize(funds, manifest["issues"])
    return dict(schema=1, purpose="pilot_actions", status=status,
                research_authorized=False, start=start.isoformat(), through=through.isoformat(),
                snapshot_sha256=snapshot, issuer_sha256=key, source_issues=manifest["issues"],
                transcription_sha256=digest(marilux) if marilux is not None else None,
                funds=funds, summary=summary)


def summarize(funds, source_issues):
    """Recompute the action totals and review status from the per-fund findings."""
    summary = dict(payment_conflicts=0, payment_corroborated=0, amount_differences=0, split_sessions=0,
                   unsupported_split_sessions=0, split_conflicts=0)
    review = bool(source_issues)
    for fund in funds.values():
        payments, splits, flags = fund["payments"], fund["splits"], fund["provider_flags"]
        summary["amount_differences"] += len(payments["amount_differences"])
        summary["payment_conflicts"] += len(payments["issues"])
        summary["payment_corroborated"] += sum(bool(i.get("secondary", {}).get("supports"))
                                              for i in payments["issues"].values())
        summary["split_sessions"] += splits["expected_sessions"]
        summary["unsupported_split_sessions"] += splits["unsupported_sessions"]
        summary["split_conflicts"] += len(splits["conflicts"])
        review |= bool(flags["receipt_review"] or flags["flagged_responses"] or payments["provider_only"]
                       or payments["issuer_only"] or payments["cash_gaps"] or not payments["issuer_window_complete"])
    review |= any(summary[k] for k in ("payment_conflicts", "amount_differences",
                                       "unsupported_split_sessions", "split_conflicts"))
    return summary, "REVIEW" if review else "CHECKED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--issuer", required=True, type=Path)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--marilux-stdin", action="store_true", help="Read secondary payment notes from stdin")
    args = vars(parser.parse_args())
    raw = sys.stdin.buffer.read(65537) if args.pop("marilux_stdin") else None
    result = audit(**args, marilux=raw)
    print(json_bytes(result).decode(), end="")
    if result["status"] == "REVIEW":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
