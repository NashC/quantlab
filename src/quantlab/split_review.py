"""Plan split evidence repairs from verified local records. Never splice deliveries."""

import argparse
import os
from datetime import date
from itertools import groupby
from pathlib import Path

from quantlab.action_evidence import audit_evidence
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, verify
from quantlab.history_coverage import STARTS, panel_symbols
from quantlab.history_events import _KNOWN_SPLITS, _document_roles, _documents
from quantlab.history_sources import _json, _read, member_hashes

_DEFAULT = ("SPY", "IEF", "BIL")
_ACTIONS = {
    "missing": "Obtain explicit dated split coverage, including sessions with no events.",
    "flagged_only": "Resolve the flagged receipt or obtain independent dated evidence for this interval.",
    "conflict": "Reconcile the effective date and new shares per old share against the original notice.",
    "single_record": "Supply one complete split ledger. Partial records cannot be spliced together.",
    "panel_record": "Supply one eligible record covering every selected fund through the capture cutoff.",
}


def _records(folders, sources, manifest, home):
    """Pin flag attribution to the audited receipts and check issuer documents against the capture."""
    flagged, issuers, seen = {}, [], set()
    for folder in folders:
        issuer = (folder / "evidence.json").exists()
        raw = _read(folder / ("evidence.json" if issuer else "receipt.json"))
        key = digest(raw)
        if key in seen or sources.get(key) != ("issuer" if issuer else "EODHD"):
            raise ValueError("Action evidence changed during split review")
        seen.add(key)
        record = _json(raw)
        if issuer:
            issuers.append(record["funds"])
        else:
            flags = set(record.get("flags", []))
            flags.update(name for name, meta in record["files"].items() if meta.get("revision", {}).get("review"))
            flagged[key] = sorted(flags)
    _document_roles(manifest, *issuers)
    if manifest and issuers:
        members = member_hashes((name, _blob(home / "history" / "objects", sha))
                                for source in manifest["sources"] for name, sha in source["files"].items()
                                if name.lower().endswith(".zip"))
        if any(doc["sha256"] in members for funds in issuers for _, _, doc in _documents(funds)):
            raise ValueError("Issuer evidence reuses a price provider ZIP member")
    return flagged


def _request(kind, first, last, sessions, scope, **details):
    return dict(kind=kind, action=_ACTIONS[kind], first=first, last=last, sessions=sessions, scope=scope, **details)


def _fund(symbol, split, days, through, sources, flagged):
    """Keep per-session support distinct from the uninterrupted ledger needed for qualification."""
    conflicts = {row["date"]: tuple(sorted(row["values"])) for row in split["conflicts"]}
    events = {row["date"] for row in split["split_events"]}
    known = {day: dict(new_per_old=str(ratio),
                       status="CONFLICT" if day in conflicts else "SUPPORTED" if day in events else "UNVERIFIED")
             for day, ratio in _KNOWN_SPLITS.get(symbol, {}).items() if days[0] <= day <= days[-1]}
    records = split["sources"]
    for key, item in records.items():
        if item["warnings"]:
            item["flagged_responses"] = [name for name in flagged.get(key, []) if name.startswith(symbol + "-")]
    clean = {key: row for key, row in records.items() if not row["warnings"]}
    # A contradiction after the study end matters for capture share units, but
    # does not erase a clean observation within the shorter economic window.
    study = [] if any(day <= through for day in conflicts) else sorted(
        key for key, row in clean.items() if row["first"] <= days[0] and row["through"] >= through)
    counts = dict(issuer_only=0, vendor_only=0, both=0)
    for span in [*split["split_events"], *split["no_split_ranges"]]:
        publishers = {sources[key] for key in span["records"]}
        kind = "both" if len(publishers) == 2 else "issuer_only" if "issuer" in publishers else "vendor_only"
        counts[kind] += span.get("sessions", 1)
    quiet = sum(row["sessions"] for row in split["no_split_ranges"])
    missing = sum(row["sessions"] for row in split["unverified"])
    if sum(counts.values()) != quiet + len(events) or quiet + len(events) + missing != len(days):
        raise ValueError("Split support does not partition the capture calendar")

    def need(day):
        span = "study" if day <= through else "capture_extension"
        if day in conflicts:
            return span, "conflict", conflicts[day]
        if any(row["first"] <= day <= row["through"] for row in clean.values()):
            return span, None, ()
        excluded = tuple(sorted(key for key, row in records.items() if row["first"] <= day <= row["through"]))
        return span, "flagged_only" if excluded else "missing", excluded

    requests = []
    for (scope, kind, excluded), group in groupby(days, need):
        if kind:
            run = list(group)
            requests.append(_request(kind, run[0], run[-1], len(run), scope, records=list(excluded)))
    if sum(row["sessions"] for row in requests) != missing:
        raise ValueError("Missing split sessions disagree with repair requests")
    if not missing and not split["complete_records"]:
        requests.append(_request("single_record", days[0], days[-1], len(days), "capture"))
    return dict(**split, event_sessions=len(events), no_split_sessions=quiet, unverified_sessions=missing,
                issuer_unverified_sessions=missing + counts["vendor_only"], publisher_support=counts,
                known_checks=known, study_complete_records=study, requests=requests)


def review_splits(folders, *, start, through, split_through=None, symbols=_DEFAULT, provider="Marilux",
                  home=None, snapshot=None):
    """Report split-only coverage and targeted retries. This cannot qualify a dataset."""
    folders = tuple(folders)
    selected = panel_symbols(symbols)
    manifest = {}
    if snapshot is not None:
        if home is None:
            raise ValueError("Supply the archive home for a pinned capture")
        manifest = verify(home, snapshot, current=True)
        present = {s for item in manifest["sources"] for s in item["symbols"]}
        if provider != manifest["provider"] or not present.issuperset(selected):
            raise ValueError("Selected provider and funds must match the capture")
        cutoff = date.fromisoformat(manifest["through"])
        if split_through is not None and split_through != cutoff:
            raise ValueError("Split horizon must match the verified capture cutoff")
        split_through = cutoff
    screen = audit_evidence(folders, start=start, through=through, split_through=split_through,
                            symbols=selected, provider=provider)
    sources, cutoff = screen["sources"], screen["split_through"]
    flagged = _records(folders, sources, manifest, home)
    days = [s.date().isoformat() for s in xnys(start, cutoff).sessions_in_range(start, cutoff)[1:]]
    funds = {s: _fund(s, screen["funds"][s]["splits"], days, through.isoformat(), sources, flagged)
             for s in selected}
    common = set(sources)
    for fund in funds.values():
        common.intersection_update(fund["complete_records"])
    requests = []
    if not common and all(fund["complete_records"] for fund in funds.values()):
        requests.append(_request("panel_record", days[0], days[-1], len(days), "capture", symbols=list(selected)))
    return dict(schema=1, purpose="split_evidence_review", research_authorized=False,
                status="COVERED" if common else "BLOCKED", snapshot=snapshot, price_provider=provider,
                start=start, through=through, split_through=cutoff, sources=sources, funds=funds,
                complete_records=sorted(common), requests=requests)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--snapshot", help="Derive the horizon from this verified price snapshot")
    parser.add_argument("--events", dest="folders", type=Path, action="append", required=True)
    parser.add_argument("--provider", choices=("Marilux", "EODHD"), default="Marilux")
    parser.add_argument("--symbols", nargs="+", choices=tuple(STARTS), default=_DEFAULT)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--split-through", type=date.fromisoformat, help="Later capture cutoff for planning")
    try:
        result = review_splits(**vars(parser.parse_args()))
        print(json_bytes(result).decode(), end="")
    except (OSError, ArithmeticError, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.exit(1, f"Split review failed · {exc}\n")
    raise SystemExit(0 if result["status"] == "COVERED" else 2)


if __name__ == "__main__":
    main()
