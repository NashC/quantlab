"""Replay per-ETF checks without assembling a panel or granting research access."""

import json
from datetime import date
from decimal import Context, Decimal, localcontext
from itertools import pairwise
from pathlib import Path

from quantlab import action_corrections
from quantlab.codec import digest, json_bytes
from quantlab.data_verification import verify_series
from quantlab.history import _blob, verify
from quantlab.history_compare import _window
from quantlab.history_coverage import ARCHIVE_STARTS, STARTS, archive_symbols
from quantlab.history_inventory import _replay
from quantlab.history_qualification import _block_repeated_series, qualify
from quantlab.history_sources import _read, state_street_cash
from quantlab.history_workbooks import gld_prices


def _index(home, keys):
    """Route by original manifest only. Replay every referenced capture before reporting."""
    membership = {}
    cutoff = date.max.isoformat()
    for key in sorted(keys):
        manifest = json.loads(_blob(home / "history" / "snapshots", key))
        cutoff = min(cutoff, manifest["through"])
        for group in manifest["sources"]:
            for symbol in group["symbols"]:
                if symbol in membership:
                    raise ValueError(f"Supply only one capture per ETF on each side ({symbol})")
                membership[symbol] = key
    return membership, cutoff


def _coverage(bars, sessions):
    days = {r["date"] for r in bars}
    missing = [day for day in sessions if day not in days]
    unexpected = sorted(days - set(sessions))
    adjacent = sum(a in days and b in days for a, b in pairwise(sessions))
    return dict(status="BLOCKED" if missing or unexpected else "PASS", missing=missing,
                unexpected=unexpected, observed_sessions=len(sessions) - len(missing), adjacent_returns=adjacent)


def _cash_check(panel, workbook, first, last):
    """Diagnostic only. An absent workbook date differs from an explicit zero."""
    if workbook is None:
        return None
    cash = {r["date"]: Decimal(r["amount"]) for r in panel["dividends"]}
    dates = sorted(d for d in cash.keys() | workbook.keys() if first < d <= last and (cash.get(d) or workbook.get(d)))
    flags = []
    with localcontext(Context(prec=96)):
        for day in dates:
            a, b = cash.get(day), workbook.get(day)
            if not a or not b or abs(a - b) > Decimal("0.0005"):
                flags.append(dict(date=day, provider=a, issuer=b))
    return dict(positive_dates=len(dates), conflicts=flags,
                workbook_rows=sum(first < day <= last for day in workbook))


def _assessment(manifest, symbol, panel, sessions, report, workbook):
    first, last = sessions[0], sessions[-1]
    detail = manifest["funds"][symbol]
    reasons = list(manifest["issues"])
    coverage = _coverage(panel["bars"], sessions)
    native = [f for f in detail["validation"].get("flags", []) if first < f["date"] <= last]
    checks = dict(coverage=coverage, blockers=reasons, native_flags=native, corrections=[])
    if coverage["status"] != "PASS":
        reasons.append("Missing or unexpected sessions in the selected window")
    if report is None:
        checks["qualification_status"] = "ARCHIVE_ONLY"
        reasons.extend(["Sector and industry captures are restricted to diagnostics",
                        "Independent action ledgers and as-traded volume remain unverified"])
        info = detail["evidence"]
        if info["flagged_responses"] or info["receipt_review"]:
            reasons.append("Provider receipt requires review")
        if native:
            reasons.append("Unresolved price or action discrepancies")
        if panel["actions"] == "missing":
            reasons.append("Provider action coverage incomplete")
        cash = checks["cash_screen"] = _cash_check(panel, workbook, first, last)
        if cash and cash["conflicts"]:
            reasons.append("Distribution differences against the State Street workbook")
    else:
        fund = report["funds"][symbol]
        checks.update(qualification_status=fund["status"], volume=fund["volume"],
                      price_flags=fund["price_flags"], independent_events=report["independent_events"]["funds"][symbol])
        reasons.extend(fund["blockers"])
        if fund["status"] != "PASS" and not fund["blockers"]:
            reasons.append("Fund qualification did not pass")
    return checks


def _compare_closes(fund, candidate, reference, sessions, **source):
    def closes(rows):
        return [dict(date=b["date"], close=b["close"]) for b in rows]

    comparison = verify_series(closes(candidate), closes(reference), sessions=sessions, fields={"close": "exact"})
    fund["close_comparison"] = dict(comparison, **source)
    if comparison["status"] != "AGREE":
        fund["blockers"].append("Raw closes disagree or comparison is incomplete")


def _supplement(home, funds, captures, bars, sessions, inventory, gld_workbook, gld_sha256):
    """Surface differences from partial deliveries without letting them clear a gate."""
    if (gld_workbook is None) != (gld_sha256 is None):
        raise ValueError("Supply both the GLD workbook and its SHA-256")
    first, last = sessions[0], sessions[-1]
    if gld_workbook is not None:
        if "GLD" not in funds or funds["GLD"]["close_comparison"] is not None:
            raise ValueError("GLD needs to be selected without a competing reference")
        data = _read(gld_workbook)
        if digest(data) != gld_sha256:
            raise ValueError("GLD workbook hash mismatch")
        prices = [r for r in gld_prices(data) if first <= r["date"] <= last
                  and Decimal(r["volume"]) > 0 and Decimal(r["close"]) > 0]
        fund = funds["GLD"]
        _compare_closes(fund, bars.get("GLD", []), prices, sessions, workbook_sha256=gld_sha256)
        fund["blockers"].append("Sponsor workbook is diagnostic only")
    if inventory is None:
        return
    _, manifest, _, prices = _replay(home, inventory, None)
    if manifest["through"] < last:
        raise ValueError("Window exceeds inventory cutoff")
    used = False
    for symbol, fund in funds.items():
        span = manifest["funds"][symbol]["raw"]
        if not span or fund["close_comparison"] is not None:
            continue
        if captures[fund["snapshot_sha256"]]["provider"] == manifest["provider"]:
            raise ValueError("Use a different provider for staged prices")
        invalid = {d for d in span["invalid_bars"] if first <= d <= last}
        rows = [dict(date=d, close=r["close"]) for (s, d), r in sorted(prices["raw"].items())
                if s == symbol and first <= d <= last and d not in invalid]
        _compare_closes(fund, bars.get(symbol, []), rows, sessions, inventory_sha256=inventory,
                        rejected_dates=sorted(invalid))
        fund["blockers"].append("Staged reference is diagnostic only")
        used = True
    if not used:
        raise ValueError("No selected ETF needs a raw reference from this inventory")


def _corrections(home, tips, funds, sessions, captures):
    for (key, symbol), tip in sorted(tips.items()):
        receipt = action_corrections.replay(home, tip)
        if (receipt["snapshot_sha256"], receipt["symbol"]) != (key, symbol):
            raise ValueError("Correction chain does not match its capture")
        entries = action_corrections.in_scope(receipt, sessions[0], sessions[-1], captures[key]["through"])
        findings = [{k: entry[k] for k in ("kind", "date", "before", "after", "status")} for entry in entries]
        funds[symbol]["corrections"].append(dict(snapshot_sha256=key, tip_sha256=tip, in_scope=findings))
        if any(row["status"] != "CONFIRMED" for row in findings):
            funds[symbol]["blockers"].append("Open or corrected action requires new qualification inputs")


def assess(home, snapshots, *, start, through, symbols=None, evidence=None, corrections=(), references=(),
           state_street=None, inventory=None, gld_workbook=None, gld_sha256=None):
    """Each status applies to one original capture, one fund and the full requested interval."""
    candidates, cutoff = _index(home, snapshots)
    refs, ref_cutoff = _index(home, references)
    requested = archive_symbols(candidates if symbols is None else symbols)
    if not set(requested) <= candidates.keys():
        raise ValueError("Every requested ETF needs a candidate capture")
    primary = {s: candidates[s] for s in requested}
    secondary = {s: refs[s] for s in requested if s in refs}
    if set(primary.values()) != set(candidates.values()) or set(secondary.values()) != set(refs.values()):
        raise ValueError("Every capture must contain at least one requested ETF")
    if set(primary.values()) & set(secondary.values()):
        raise ValueError("Use distinct candidate and reference captures")
    extended = STARTS.keys().isdisjoint(requested)
    if extended and any(x is not None for x in (inventory, gld_workbook, gld_sha256)):
        raise ValueError("Supplemental close comparisons require core funds")
    if (extended and evidence is not None) or (not extended and state_street is not None):
        raise ValueError("Use --events for core funds or --state-street for sector and industry diagnostics")
    _, sessions = _window(requested, start, through, min(cutoff, ref_cutoff))
    first, last = sessions[0], sessions[-1]

    def current_tips():
        return {(key, s): v for (key, s), v in action_corrections.tips(home).items()
                if key in (primary.get(s), secondary.get(s))}

    tips = current_tips()
    pins = tuple(corrections)
    if len(set(pins)) != len(pins) or not set(pins) <= set(tips.values()):
        raise ValueError("Expected distinct current correction tips for selected captures")
    book, workbook_sha = {}, None
    if state_street is not None:
        data = _read(state_street)
        workbook_sha = digest(data)
        with localcontext(Context(prec=96)):
            book = state_street_cash(data, symbols=requested, components={})

    funds, captures, bars, reference_bars = {}, {}, {}, {}
    for side, index, histories in (("candidate", primary, bars), ("reference", secondary, reference_bars)):
        for key in sorted(set(index.values())):
            selected = sorted(s for s in index if index[s] == key)
            report = None
            if not extended and side == "candidate":
                report = qualify(home, key, evidence=evidence, symbols=selected, start=start, through=through)
                manifest = report["current_assessment"]
            else:
                manifest = verify(home, key, current=True)
            panels = json.loads(_blob(home / "history" / "objects", manifest["normalized_sha256"]))
            captures[key] = dict(role=side, provider=manifest["provider"], symbols=selected,
                                 through=manifest["through"], issues=manifest["issues"],
                                 normalized_sha256=manifest["normalized_sha256"])
            if report:
                captures[key].update(qualification_sha256=digest(json_bytes(report)),
                                     evidence_sha256=report["independent_events"]["evidence_sha256"])
            for symbol, panel in panels.items():
                rows = [r for r in panel["bars"] if first <= r["date"] <= last]
                if rows:
                    histories[symbol] = rows
                if symbol not in selected:
                    continue
                if side == "candidate":
                    scoped = dict(panel, bars=rows)
                    fund = _assessment(manifest, symbol, scoped, sessions, report, book.get(symbol))
                    funds[symbol] = dict(fund, snapshot_sha256=key, close_comparison=None)
                else:
                    if captures[primary[symbol]]["provider"] == manifest["provider"]:
                        raise ValueError("Use a different price provider for the reference")
                    info = manifest["funds"][symbol]["evidence"]
                    if manifest["issues"] or info.get("flagged_responses") or info.get("receipt_review"):
                        funds[symbol]["blockers"].append("Reference receipt requires review")
                    _compare_closes(funds[symbol], bars.get(symbol, []), rows, sessions, snapshot_sha256=key)
    _supplement(home, funds, captures, bars, sessions, inventory, gld_workbook, gld_sha256)
    if len({c["evidence_sha256"] for c in captures.values() if "evidence_sha256" in c}) > 1:
        raise ValueError("Independent event evidence changed during assessment")
    _block_repeated_series(bars, funds)
    _block_repeated_series(reference_bars, {s: funds[s] for s in secondary})
    _corrections(home, tips, funds, sessions, captures)
    if tips != current_tips():
        raise ValueError("Correction tips changed during assessment")
    for fund in funds.values():
        if fund["close_comparison"] is None:
            fund["blockers"].append("Missing cross-provider raw closes")
        fund["blockers"] = list(dict.fromkeys(fund["blockers"]))
        fund["status"] = "BLOCKED" if fund["blockers"] else "PASS"
    passing = sorted(s for s in requested if funds[s]["status"] == "PASS")
    return dict(schema=1, purpose="individual_etf_quality_only", research_authorized=False,
                status="PASS" if len(passing) == len(requested) else "BLOCKED",
                calendar="XNYS", start=first, through=last, expected_sessions=len(sessions),
                expected_returns=len(sessions) - 1, captures=captures, state_street_sha256=workbook_sha,
                funds=funds, passing=passing, funds_passing=len(passing))


def arguments(commands):
    parser = commands.add_parser("etf-qualification", help="Check each ETF separately for a fixed session window")
    parser.add_argument("--snapshot", action="append", required=True)
    parser.add_argument("--reference", action="append", default=[], help="Second provider capture for raw closes")
    parser.add_argument("--inventory", help="Compare remaining core symbols to staged Marilux raw bars")
    parser.add_argument("--gld-workbook", type=Path, help="Sponsor prices for GLD diagnostics")
    parser.add_argument("--gld-sha256")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--symbols", nargs="+", choices=sorted(ARCHIVE_STARTS))
    parser.add_argument("--events", type=Path, help="Independent action evidence for core ETFs")
    parser.add_argument("--state-street", type=Path, help="Distribution workbook for sector and industry diagnostics")
    parser.add_argument("--correction", action="append", default=[], help="Require a specific current correction tip")


def run(args, home):
    result = assess(home, args.snapshot, start=args.start, through=args.through, symbols=args.symbols,
                    evidence=args.events, corrections=args.correction, references=args.reference,
                    state_street=args.state_street, inventory=args.inventory,
                    gld_workbook=args.gld_workbook, gld_sha256=args.gld_sha256)
    print(json_bytes(result).decode(), end="")
    if result["status"] != "PASS":
        raise SystemExit(2)
