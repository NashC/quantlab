"""Read-only, fixed membership ETF diagnostics. No panels, purchases, releases or study approvals."""

import argparse
import os
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path

from quantlab import action_corrections, historian, research_grades, world_database, world_screen
from quantlab.archive_comparison import action_revisions
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_coverage import ARCHIVE_STARTS, INDUSTRY_STARTS, SECTOR_STARTS, STARTS
from quantlab.history_sources import _json, _read
from quantlab.lineage import ROOT
from quantlab.study_acceptance import _raw_panel

# Freeze membership independently of arrival order, coverage and grade. World
# additions are pinned to the US listing identities observed in the directory.
WORLD = {
    "AGG": "US4642872265", "ANGL": "US92189F4375", "BND": "US9219378356",
    "CWB": "US78464A3591", "DBC": "US46138B1035", "EMB": "US4642882819",
    "HYG": "US4642885135", "LQD": "US4642872422", "TIP": "US4642871762",
}
GROUPS = {
    "us_equity": ("SPY", "QQQ", "IWM"), "international_equity": ("EFA", "EEM"),
    "treasury": ("BIL", "IEF", "TLT", "TIP"), "broad_bonds": ("AGG", "BND"),
    "credit": ("LQD", "HYG", "ANGL", "CWB", "EMB"), "commodity": ("GLD", "DBC"),
    "real_estate": ("VNQ",), "sector": tuple(SECTOR_STARTS), "industry": tuple(INDUSTRY_STARTS),
}
GROUP = {s: group for group, members in GROUPS.items() for s in members}


def _warehouse(home, database, python):
    raw = subprocess.check_output([python, "-I", "-B", ROOT / "market/archive_screen.py",
                                   database, "--history", home / "history"])
    screen = _json(raw)
    if (screen["purpose"] != "historian_reference_screen" or screen["schema"] != 1
            or screen["audit"]["source_reconciliation"] != "PASS" or screen["research_authorized"] is not False):
        raise ValueError("Expected a reconciled historian screen")
    inventory = {}
    for symbol in sorted(ARCHIVE_STARTS):
        item = screen["funds"].get(symbol + ".US")
        if not item:
            continue
        key = item["snapshot"]
        manifest = _json(_blob(home / "history/snapshots", key))
        if (manifest["provider"] != "EODHD" or manifest["schema"] != (2 if symbol in STARTS else 3)
                or item["research_authorized"] is not False):
            raise ValueError("Unexpected archive source or membership")
        normalized = manifest["normalized_sha256"]
        bars = _json(_blob(home / "history/objects", normalized))[symbol]["bars"]
        if len(bars) != item["bars"] or (bars[0]["date"], bars[-1]["date"]) != (item["first"], item["through"]):
            raise ValueError("Warehouse selection changed")
        revised = any(c["raw_changes"] or action_revisions(c) for c in item["comparisons"])
        inventory[symbol] = (bars, dict(
            source="etf_warehouse", snapshot=key, normalized_sha256=normalized,
            integrity_gaps=["Resolve conflicting delivery revisions"] if revised else [],
            archive_status=item["status"], archive_blockers=item["blockers"], warnings=item["warnings"]))
    return inventory, digest(json_bytes(screen))


def _world(path):
    """Replay the two US directories and only the selected original endpoints at one fixed prefix."""
    with closing(historian.connection(path)) as db:
        last, = db.execute("SELECT coalesce(max(rowid),0) FROM responses").fetchone()

        def read(job):
            item = db.execute(f"SELECT {world_database.COLUMNS} FROM responses WHERE job=? AND rowid<=?",
                              (job, last)).fetchone()
            if item is None:
                return None
            receipt, rows = world_database.checked(item, {"active US", "delisted US"})
            return dict(sha256=receipt[5], received=receipt[-1]), rows

        inventory, directories, listings = {}, {}, defaultdict(list)
        for job in ("active US", "delisted US"):
            result = read(job)
            if result is None:
                continue
            directories[job], rows = result
            for market, population, _, code, _, _, currency, asset, isin, _ in historian.listing_rows(job, rows):
                if code in WORLD:
                    listings[code].append(dict(market=market, code=code, currency=currency,
                                               population=population, asset=asset, isin=isin))
        for symbol, isin in sorted(WORLD.items()):
            histories, receipts, gaps = {}, {}, []
            for kind in historian.KINDS:
                result = read(f"{kind} US {symbol}")
                if result is not None:
                    receipts[kind], histories[kind] = result
            identity = listings[symbol]
            if len(directories) != 2 or identity != [dict(market="US", code=symbol, currency="USD",
                                                         population="active", asset="ETF", isin=isin)]:
                gaps.append("Verify one active USD ETF listing, expected ISIN and both US directories")
            findings = world_screen.screen("US", symbol, identity, histories)
            blockers = [f"{kind} {reason} ({n})" for level, kind, reason, n, _ in findings if level == "BLOCK"]
            warnings = [f"{kind} {reason} ({n})" for level, kind, reason, n, _ in findings if level != "BLOCK"]
            invalid_prices = any(level == "BLOCK" and kind == "eod" for level, kind, *_ in findings)
            bars = [] if invalid_prices else [
                dict(date=r["date"], close=format(world_screen._number(r["close"]), "f"))
                for r in histories["eod"]]
            inventory[symbol] = (bars, dict(
                source="world", receipts=receipts, isin=isin, integrity_gaps=gaps + blockers,
                archive_status="BLOCK" if gaps or blockers else "REVIEW" if any(
                    level == "REVIEW" for level, *_ in findings) else "SCREENED",
                archive_blockers=blockers, warnings=warnings))
    return inventory, dict(last_rowid=last, directories=directories, screen_version=world_screen.SCREEN_VERSION)


def _sessions(start, through):
    first, last = date.fromisoformat(start), date.fromisoformat(through)
    if first >= last or first < min(STARTS.values()):
        raise ValueError("Choose two ordered historical sessions")
    days = [t.date().isoformat() for t in xnys(first, last).sessions_in_range(first, last)]
    if not days or (days[0], days[-1]) != (start, through):
        raise ValueError("Use two ISO XNYS sessions")
    return days


def _rank(inventory, days):
    start, through = days[0], days[-1]
    panel, funds = {}, {}
    for symbol in sorted(GROUP):
        bars, details = inventory.get(symbol, ([], dict(
            source=None, archive_status="MISSING", archive_blockers=[], warnings=[],
            integrity_gaps=["Supply the worldwide archive" if symbol in WORLD else "Locate the ETF capture"])))
        panel[symbol] = rows = [r for r in bars if start <= r["date"] <= through]
        present = {r["date"] for r in rows}
        missing = [day for day in days if day not in present]
        funds[symbol] = dict(details, group=GROUP[symbol], rows=len(rows), missing_sessions=len(missing),
                             missing_examples=missing[:5], unexpected=sorted(present.difference(days))[:5],
                             bars_sha256=digest(json_bytes(rows)), research_authorized=False)
    checks, complete = _raw_panel(panel, sorted(GROUP), days)
    for symbol, fund in funds.items():
        gaps = fund["integrity_gaps"] + checks["blockers"].get(symbol, [])
        fund["grade"] = fund["archive_grade"] = research_grades.exploratory_grade(
            complete_raw=symbol in complete, integrity_ok=not gaps)
        fund["integrity_gaps"] = gaps
        if symbol in WORLD and fund["source"] and len(fund["receipts"]) < len(historian.KINDS):
            pending = [kind for kind in historian.KINDS if kind not in fund["receipts"]]
            step = "Await scheduled US archive endpoints for " + symbol + " · " + ", ".join(pending)
        elif gaps:
            step = gaps[0]
        elif symbol not in STARTS:
            step = "Keep archive-only. Establish eligible paired prices and independent action evidence"
        elif fund["archive_blockers"]:
            step = fund["archive_blockers"][0]
        else:
            step = "Replay paired Marilux prices and independent actions for this window"
        fund["next_step"] = step
    return funds


def assess(home, warehouse, *, start="2019-11-11", through="2026-12-11", world=None,
           python=sys.executable, snapshot=None, events=None, profile="buy_and_hold"):
    if (snapshot is None) != (events is None) or profile not in ("buy_and_hold", "periodic"):
        raise ValueError("Pair --snapshot with --events and choose a supported profile")
    days = _sessions(start, through)
    inventory, screen_hash = _warehouse(home, warehouse, python)
    world_info = None
    if world is not None:
        additions, world_info = _world(world)
        inventory.update(additions)
    funds = _rank(inventory, days)
    tips = action_corrections.tips(home)
    for symbol, fund in funds.items():
        tip = tips.get((fund.get("snapshot"), symbol))
        fund["correction_tip_sha256"] = tip
        if tip is not None:
            fund["warnings"] = [*fund["warnings"], "Replay current action decisions before using returns"]
    evidence = None
    if snapshot is not None:
        evidence = digest(_read(events / "evidence.json"))
        replayed = 0
        for symbol in sorted(STARTS):
            fund = funds[symbol]
            if fund["grade"] == "D":
                continue
            report = research_grades.assess(home, events, snapshot=snapshot, references=[fund["snapshot"]],
                                             symbols=[symbol], start=start, through=through, profile=profile)
            if report["research_authorized"] is not False or report["grade"] not in ("A", "B", "C", "D"):
                raise ValueError("Unexpected research grade")
            fund.update(grade=report["grade"], next_step=report["next_step"],
                        replay={k: report[k] for k in ("blockers", "strict_blockers", "qualification_sha256",
                                                       "warnings", "grade_b_policy")})
            replayed += 1
            if evidence != digest(_read(events / "evidence.json")):
                raise ValueError("Issuer evidence changed during grading")
        if not replayed:
            raise ValueError("No eligible core references")
    if tips != action_corrections.tips(home):
        raise ValueError("Action decisions changed during grading")
    counts = Counter(f["grade"] for f in funds.values())
    return dict(schema=1, purpose="individual_etf_universe", research_authorized=False, study_authorized=False,
                start=start, through=through, calendar="XNYS", sessions=len(days), sessions_sha256=digest(json_bytes(days)),
                membership_sha256=digest(json_bytes(dict(groups=GROUPS, world_isins=WORLD))),
                profile=profile, primary=snapshot, warehouse_screen_sha256=screen_hash, world=world_info,
                evidence_sha256=evidence,
                archive_counts={grade: sum(f["archive_grade"] == grade for f in funds.values()) for grade in "CD"},
                counts={grade: counts[grade] for grade in "ABCD"}, funds=funds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.getenv("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--warehouse", type=Path, required=True)
    parser.add_argument("--market-python", dest="python", default=sys.executable)
    parser.add_argument("--world", type=Path, help="Original worldwide SQLite vintage")
    parser.add_argument("--start", default="2019-11-11")
    parser.add_argument("--through", default="2026-12-11")
    parser.add_argument("--snapshot", help="Optional paired core Marilux snapshot")
    parser.add_argument("--events", type=Path)
    parser.add_argument("--profile", choices=("buy_and_hold", "periodic"), default="buy_and_hold")
    result = assess(**vars(parser.parse_args()))
    sys.stdout.buffer.write(json_bytes(result))


if __name__ == "__main__":
    main()
