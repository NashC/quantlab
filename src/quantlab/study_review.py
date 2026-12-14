"""Compare Treasury and fixed SPY/BIL readiness against the same archived prices, offline."""

import argparse
import json
import os
import re
import subprocess
from datetime import date
from fractions import Fraction
from pathlib import Path
from tempfile import NamedTemporaryFile

from quantlab import acquisition_inventory, action_corrections, cash_reconciliation, decision_sensitivity
from quantlab import readiness, research_dataset
from quantlab import split_review, study_registration
from quantlab.close_uncertainty import _bp
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_events import _cash_gaps, _read_evidence
from quantlab.history_qualification import qualify
from quantlab.lineage import _provenance
from quantlab.records import now
from quantlab.study_acceptance import _raw_panel
from quantlab.study_registration import FIRST, LAST, SYMBOLS
from quantlab.study_review_page import render

_PAIR = ["BIL", "SPY"]
_ROUNDING = {"rounding_both_fit", "rounding_staged_only"}


def _group(blockers):
    """Keep original messages in the source reports. Collapse only dated repetitions here."""
    groups = {}
    for message in blockers:
        match = re.fullmatch(r"([A-Z]+) · (\d{4}-\d\d-\d\d) (\w+)", message)
        label = message if not match else f"{match[1]} · {match[3]}"
        item = groups.setdefault(label, dict(reason=label, dates=[], count=0))
        item["count"] += 1
        if match:
            item["dates"].append(match[2])
    return list(groups.values())


def _quotes(days, primary, other, ledgers):
    """Rank disputed marks by effects on share counts before considering interim quotes."""
    checks, left = _raw_panel(primary, SYMBOLS, days)
    comparison, right = _raw_panel(other, SYMBOLS, days)
    ranked, unavailable = [], {}
    for symbol in SYMBOLS:
        ledger = ledgers.get(symbol, {}).get("dividends")
        if symbol not in left or symbol not in right:
            unavailable[symbol] = "Resolve missing or repeated raw prices"
            continue
        dates = sorted(d for d in ledger.rows if days[1] <= d <= days[-1]) if ledger else []
        complete = (ledger and ledger.first <= days[1] and ledger.through >= days[-1]
                    and not ledger.provisional(days[1], days[-1])
                    and not any(_cash_gaps(symbol, days[1], dates, days[-1])))
        if not complete:
            unavailable[symbol] = "Verify cash coverage before identifying reinvestment dates"
        for day in days:
            a, b = left[symbol][day], right[symbol][day]
            if a == b:
                continue
            low, high = sorted((a, b))
            spread = high / low - 1
            if day in (days[0], days[-1]):
                kind, effect = "endpoint", None
            elif not complete:
                kind, effect = "unknown", None
            elif day in ledger.rows:
                cash = Fraction(ledger.rows[day])
                kind, effect = "reinvestment", (1 + cash / low) / (1 + cash / high) - 1
            else:
                kind, effect = "interim", None
            priority = ("endpoint", "reinvestment", "unknown", "interim").index(kind)
            rank = (priority, -(effect if effect is not None else spread), symbol, day)
            ranked.append((rank, dict(symbol=symbol, date=day, kind=kind, high_over_low_gap_bp=_bp(spread),
                                      reinvestment_spread_bp=None if effect is None else _bp(effect))))
    return dict(primary=checks, reference=comparison, unavailable=unavailable,
                assumption="Buy and hold with common splits and issuer cash reinvested at each ex-date close",
                findings=[row for _, row in sorted(ranked)])


def _join(treasury, preflight, pair, provenance, splits, cash, *, snapshot, reference,
          paired_inventory, dividend_inventory):
    """Require a common provenance chain. Supplemental evidence cannot promote either route."""
    start, end = date.fromisoformat(FIRST), date.fromisoformat(LAST)
    cutoff = treasury["current_assessment"]["through"]
    issuer = treasury["independent_events"]["evidence_sha256"]
    pins = preflight["pins"]
    if (not issuer or pins["evidence"] != issuer or pair["evidence"]["evidence.json"] != issuer
            or splits["sources"].get(issuer) != "issuer"
            or pins["qualification"] != digest(json_bytes(treasury))):
        raise ValueError("Issuer evidence or qualification changed during review")
    inputs = pair["inputs"]
    if (any(r["research_authorized"] is not False for r in (treasury, pair, provenance, splits))
            or treasury["verified_snapshot"] != snapshot or pins["snapshot"] != snapshot
            or inputs["snapshot"] != snapshot or inputs["references"] != [reference]
            or splits["snapshot"] != snapshot or provenance["snapshot"] != snapshot
            or provenance["symbols"] != SYMBOLS or inputs["symbols"] != _PAIR
            or sorted(treasury["funds"]) != SYMBOLS or sorted(splits["funds"]) != SYMBOLS
            or inputs["profile"] != "buy_and_hold" or preflight["cutoff"] != cutoff
            or pair["normalized"][snapshot] != treasury["current_assessment"]["normalized_sha256"]
            or (preflight["first"], preflight["last"], preflight["symbols"]) != (FIRST, LAST, SYMBOLS)
            or sorted(pair["funds"]) != _PAIR
            or provenance["capture_through"] != cutoff or splits["split_through"].isoformat() != cutoff
            or (splits["start"], splits["through"]) != (start, end)
            or any((r["start"], r["through"]) != (FIRST, LAST) for r in (treasury, provenance, inputs))):
        raise ValueError("Inconsistent review scope")
    if cash is not None:
        if (cash["schema"] != 2 or sorted(cash["funds"]) != SYMBOLS or cash["study_authorized"] is not False
                or cash["research_authorized"] is not False or cash["corrections_applied"] is not False
                or cash["issuer_sha256"] != issuer or cash["paired_inventory"] != paired_inventory
                or paired_inventory not in provenance["matched_inventory_ids"]
                or cash["dividend_inventory"] != dividend_inventory or cash["reference"] != reference
                or (cash["start"], cash["through"]) != (FIRST, LAST)
                or cash["protocol_sha256"] != digest(json_bytes(study_registration.protocol()))):
            raise ValueError("Unrelated cash evidence or changed study protocol")
    elif paired_inventory or dividend_inventory:
        raise ValueError("Missing requested cash review")
    for r in (treasury, pair):
        if r["status"] != ("BLOCKED" if r["blockers"] else "PASS"):
            raise ValueError("Missing or inconsistent qualification result")
    if (preflight["checks"]["qualification"] != ("Passed" if treasury["status"] == "PASS" else "Blocked")
            or (treasury["status"] == "PASS" and preflight["issues"])):
        raise ValueError("Treasury preflight differs from qualification")
    return issuer


def _primary_decisions(home, snapshot, cutoff):
    """Check outstanding actions that could still stop release after price qualification."""
    records = {}
    for (identity, symbol), tip in action_corrections.tips(home).items():
        if identity == snapshot and symbol in SYMBOLS:
            revision = action_corrections.replay(home, tip)
            entries = action_corrections.in_scope(revision, FIRST, LAST, cutoff)
            records[symbol] = dict(head=tip, unresolved=[
                {k: row[k] for k in ("date", "kind", "status")} for row in entries if row["status"] != "CONFIRMED"])
    return records


def _routes(treasury, preflight, pair, provenance, splits, cash, decisions):
    routes = {}
    for name, check, symbols in (("treasury", treasury, SYMBOLS), ("fixed_spy_bil", pair, _PAIR)):
        issues = list(check["blockers"])
        holds = list(provenance["blockers"])
        for s in symbols:
            for conflict in splits["funds"][s]["conflicts"]:
                if name == "treasury" or conflict["date"] <= LAST:
                    holds.append(f"{s} · {conflict['date']} split_conflict")
        if cash:
            for s in symbols:
                holds.extend(f"{s} · {issue}" for issue in cash["funds"][s]["review_issues"])
            for row in cash["findings"]:
                if row["symbol"] in symbols and row["classification"] not in _ROUNDING:
                    holds.append(f"{row['symbol']} · {row['date']} {row['classification']}")
        if name == "treasury":
            for symbol, record in sorted(decisions.items()):
                holds.extend(f"{symbol} · {r['date']} {r['kind']} {r['status']}" for r in record["unresolved"])
            for symbol, fund in preflight["funds"].items():
                issues.extend(f"{symbol} · {issue}" for issue in fund["issues"])
        if check["status"] == "BLOCKED":
            action = (preflight["action"] if name == "treasury" else
                      "Resolve the scoped research findings and repeat research check.")
        elif holds:
            action = "Resolve additional evidence conflicts before owner review."
        else:
            action = "Review this exact qualification for separate owner approval."
        routes[name] = dict(symbols=symbols, status="BLOCKED" if issues or holds else "OWNER_REVIEW",
                            qualification_status=check["status"], qualification_sha256=digest(json_bytes(check)),
                            findings=_group(issues), review_holds=holds, research_authorized=False, next_step=action)
    return routes


def _priorities(provenance, splits, cash, pair, quotes, preflight, decisions):
    """Order evidence requests by shared blockers, material actions and price exposure."""
    queue = []

    def add(scope, issue, action, routes=("treasury", "fixed_spy_bil")):
        queue.append(dict(priority=len(queue) + 1, scope=scope, issue=issue, retry_when=action,
                          routes=list(routes) if scope != "IEF" else ["treasury"]))

    if provenance["blockers"]:
        add("Both studies", "Paired download evidence incomplete", provenance["next_action"])
    for symbol in [*_PAIR, "IEF"]:
        for row in splits["funds"][symbol]["requests"]:
            add(symbol, f"Split evidence · {row['first']} to {row['last']} · {row['kind'].replace('_', ' ')}",
                row["action"], ("treasury",) if row["scope"] != "study" else ("treasury", "fixed_spy_bil"))
    for row in splits["requests"]:
        add("Treasury", "Separate split records", row["action"], ("treasury",))
    gaps = sum(item["uncovered_sessions"]["splits"] for item in preflight["funds"].values())
    if gaps:
        add("Treasury", f"{gaps:,} fund-sessions outside the primary split record",
            f"Supply one eligible action record through {preflight['cutoff']}. Recheck share units.", ("treasury",))
    for symbol, record in sorted(decisions.items()):
        for row in record["unresolved"]:
            add(symbol, f"{row['kind']} decision · {row['date']} · {row['status']}",
                "Review the current decision and requalify the affected source before release.",
                ("treasury",) if row["date"] > LAST else ("treasury", "fixed_spy_bil"))
    if cash:
        for symbol, fund in sorted(cash["funds"].items()):
            for issue in fund["review_issues"]:
                add(symbol, issue, "Verify distribution coverage and the full adjusted price series.")
        for row in cash["findings"]:
            if row["classification"] not in _ROUNDING:
                add(row["symbol"], f"Distribution · {row['date']} · {row['absolute_impact_bp']} bp daily",
                    row["next_step"])
    for symbol, detail in sorted(pair["funds"].items()):
        mismatches = sum(reason.endswith(" dividend_mismatch") for reason in detail["blockers"])
        if mismatches:
            add(symbol, f"{mismatches} fixed allocation dividend flags",
                "Check original reference amounts against issuer terms, then rerun after split verification.",
                ("fixed_spy_bil",))
    for symbol, metrics in sorted(pair["sensitivity"].items()):
        raw = metrics["raw"]
        if raw and raw["worst"]["exceeded"]:
            add(symbol, f"Fixed allocation price limit exceeded · worst on {raw['worst']['date']}",
                "Verify the dated market close and rerun the comparison with reviewed prices.", ("fixed_spy_bil",))
    for symbol, issue in sorted(quotes["unavailable"].items()):
        add(symbol, "Incomplete quote assessment", issue)
    lasting = [row for row in quotes["findings"] if row["kind"] in ("endpoint", "reinvestment")]
    for symbol in dict.fromkeys(row["symbol"] for row in lasting):
        dates = [row["date"] for row in lasting if row["symbol"] == symbol]
        add(symbol, f"Disputed entry, exit or reinvestment prices · {', '.join(dates)}",
            f"Seek venue evidence first for {symbol} on {dates[0]}. Check cash separately.")
    return queue


def review(home, *, snapshot, reference, events, paired_inventory=None, dividend_inventory=None,
           extra_events=(), reference_splits=False):
    if (paired_inventory is None) != (dividend_inventory is None):
        raise ValueError("Supply both staged inventory IDs together")
    start, end = date.fromisoformat(FIRST), date.fromisoformat(LAST)
    provenance = acquisition_inventory.provenance(home, snapshot, SYMBOLS, start, end)
    if paired_inventory is not None and paired_inventory not in provenance["matched_inventory_ids"]:
        raise ValueError("Price inventory does not match this capture")
    treasury = qualify(home, snapshot, evidence=events, symbols=SYMBOLS, start=start, through=end)
    preflight = readiness.assess_treasury(home, snapshot=snapshot, events=events)
    pair, _, _ = research_dataset.assemble(
        home, events, snapshot=snapshot, references=[reference], symbols=_PAIR, start=FIRST, through=LAST,
        profile="buy_and_hold", reference_splits=reference_splits)
    splits = split_review.review_splits([events, *extra_events], home=home, snapshot=snapshot,
                                        start=start, through=end, symbols=SYMBOLS)
    cash = (cash_reconciliation.investigate(home, reference, paired_inventory, dividend_inventory, events)
            if paired_inventory is not None else None)
    issuer = _join(treasury, preflight, pair, provenance, splits, cash, snapshot=snapshot, reference=reference,
                   paired_inventory=paired_inventory, dividend_inventory=dividend_inventory)
    kind, key, ledgers = _read_evidence(events, treasury["current_assessment"])
    if kind != "issuer" or key != issuer:
        raise ValueError("Issuer ledger changed before quote review")
    _, days = _window(SYMBOLS, start, end, preflight["cutoff"])

    def prices(identity):
        data = json.loads(_blob(home / "history" / "objects", pair["normalized"][identity]))
        return {s: [r for r in data.get(s, {}).get("bars", []) if FIRST <= r["date"] <= LAST] for s in SYMBOLS}

    quotes = _quotes(days, prices(snapshot), prices(reference), ledgers)
    decisions = _primary_decisions(home, snapshot, preflight["cutoff"])
    routes = _routes(treasury, preflight, pair, provenance, splits, cash, decisions)
    priorities = _priorities(provenance, splits, cash, pair, quotes, preflight, decisions)
    for name, route in routes.items():
        route["priority_ids"] = [row["priority"] for row in priorities if name in row["routes"]]
    research_dataset.check_current(home, pair)
    return dict(schema=2, purpose="study_evidence_review", research_authorized=False, historical_decision=None,
                status="BLOCKED" if any(r["status"] == "BLOCKED" for r in routes.values()) else "OWNER_REVIEW",
                priorities=priorities, primary_action_decisions=decisions,
                protocol_sha256=digest(json_bytes(study_registration.protocol())), routes=routes,
                provenance=provenance, splits=splits, cash=cash, quotes=quotes, treasury=treasury,
                treasury_preflight=preflight, fixed_spy_bil=pair, rehearsal=decision_sensitivity.rehearse())


def _write_new(path, data):
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


def bundle_files(result, revision, observed):
    """Reproduce the exact private review handoff for publication or read-only verification."""
    raw = json_bytes(result)
    files = {"review.json": raw, "Study-review.html": render(result).encode(),
             "provenance.json": json_bytes(result["provenance"])}
    checkout = {k: revision[k] for k in ("commit", "dirty", "code_sha256", "lock_sha256", "python")}
    for question, name in (("Q1", "treasury"), ("Q2", "fixed_spy_bil")):
        route = result["routes"][name]
        check = result[name]
        if digest(json_bytes(check)) != route["qualification_sha256"]:
            raise ValueError("Scoped qualification differs from the combined review")
        tasks = [task for task in result["priorities"] if name in task["routes"]]
        if [task["priority"] for task in tasks] != route["priority_ids"]:
            raise ValueError("Inconsistent scoped priorities")
        handoff = dict(schema=1, purpose="study_evidence_handoff", question=question, route=name,
                       reviewed_at_utc=observed, checkout=checkout, combined_review_sha256=digest(raw),
                       snapshot=result["provenance"]["snapshot"], capture_cutoff=result["provenance"]["capture_through"],
                       start=FIRST, through=LAST, primary_issuer_sha256=result["treasury_preflight"]["pins"]["evidence"],
                       diagnostic_sources=result["splits"]["sources"], historical_decision=None, registration=None,
                       check=check, follow_up=tasks, **route)
        files[question + ".json"] = json_bytes(handoff)
    return files


def checksums(files):
    return "".join(f"{digest(files[key])}  {key}\n" for key in sorted(files)).encode()


def _bundle(folder, result, revision):
    """Publish private scoped reports. Write the checksum list last as the completion marker."""
    files = bundle_files(result, revision, now())
    folder.mkdir(mode=0o700)
    for name, data in files.items():
        _write_new(folder / name, data)
    _write_new(folder / "SHA256SUMS", checksums(files))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--reference", required=True, help="One EODHD pilot including all three funds")
    parser.add_argument("--events", type=Path, required=True, help="Issuer evidence for both qualification paths")
    parser.add_argument("--extra-events", type=Path, action="append", default=[], help="Split diagnostics only")
    parser.add_argument("--reference-splits", action="store_true", help="Only for fixed SPY/BIL")
    parser.add_argument("--paired-inventory")
    parser.add_argument("--dividend-inventory")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--html", type=Path, help="Also create a new private offline summary page")
    output.add_argument("--bundle", type=Path, help="Create a new private directory with both scoped reports")
    try:
        args = vars(parser.parse_args())
        page, bundle = args.pop("html"), args.pop("bundle")
        target = page or bundle
        if target is not None:
            parent = target.parent.resolve(strict=True)
            if ((page is not None and page.suffix != ".html") or target.is_symlink() or target.exists()
                    or not parent.is_dir() or parent.is_relative_to((args["home"] / "history").resolve())
                    or any((p / ".git").exists() for p in (parent, *parent.parents))):
                raise ValueError("Choose a new private output outside the archive and Git checkouts")
        revision = _provenance() if bundle else None
        result = review(**args)
        raw = json_bytes(result)
        if page is not None:
            _write_new(page, render(result).encode())
        if bundle is not None:
            if _provenance() != revision:
                raise ValueError("Checkout changed during study review")
            _bundle(bundle, result, revision)
        print(raw.decode(), end="")
    except (OSError, ArithmeticError, ValueError, TypeError, KeyError, IndexError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Study review failed · {exc}\n")
    if result["status"] != "OWNER_REVIEW":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
