"""Compare independent action records before price acquisition, without joining deliveries."""

from datetime import date
from decimal import Decimal
from itertools import groupby
from pathlib import Path

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history_coverage import STARTS, _gaps, panel_symbols
from quantlab.history_events import _KNOWN_SPLITS, _cash_gaps, _document_roles, _read_evidence
from quantlab.history_sources import _json, _read
from quantlab.records import now

_PRIORITY = ("SPY", "IEF", "BIL")


def _sources(folders, provider):
    if provider not in {"Marilux", "EODHD"} or not folders:
        raise ValueError("Supply evidence folders and a supported price provider")
    documents, responses, sources = set(), set(), {}
    issuers = []
    for folder in folders:
        source, key, funds = _read_evidence(folder, {"provider": provider})
        if not source or key in sources:
            raise ValueError("Supply distinct action records")
        if source == "EODHD":
            raw = _read(folder / "receipt.json")
            if digest(raw) != key:
                raise ValueError("Receipt changed during comparison")
            responses.add(key)
            responses.update(entry["sha256"] for entry in _json(raw)["files"].values())
        else:
            raw = _read(folder / "evidence.json")
            if digest(raw) != key:
                raise ValueError("Issuer record changed during comparison")
            issuers.append(_json(raw)["funds"])
            for fund in funds.values():
                for ledger in fund.values():
                    documents.update(ledger.documents or (ledger.sha256,))
        sources[key] = (source, funds)
    # Renaming an original in a second folder cannot change its evidentiary role.
    _document_roles({}, *issuers)
    if responses & documents:
        raise ValueError("Issuer record reuses a supplied EODHD file")
    return sources


def _split_support(sessions, clean, ledgers, reports):
    """Partition supported sessions by the exact records backing each claim."""
    eligible = sorted(key for key in ledgers if not reports[key]["warnings"])

    def witnesses(day):
        if day not in clean:
            return ()
        stamp = day.isoformat()
        return tuple(key for key in eligible if ledgers[key].first <= stamp <= ledgers[key].through)

    events, quiet = [], []
    for keys, days in groupby(sessions, witnesses):
        if not keys:
            continue
        # Conflicts (including an event opposite an explicit absence) were
        # removed from clean, so all witnesses agree on the share terms.
        rows = ledgers[keys[0]].rows
        for event, run in groupby((day.isoformat() for day in days), rows.__contains__):
            dates = list(run)
            if event:
                events.extend(dict(date=day, new_per_old=rows[day], records=list(keys)) for day in dates)
            else:
                quiet.append(dict(first=dates[0], last=dates[-1], sessions=len(dates), records=list(keys)))
    return dict(split_events=events, no_split_ranges=quiet)


def _audit(symbol, kind, sessions, sources):
    first, last = sessions[0].isoformat(), sessions[-1].isoformat()
    ledgers, reports, covered, complete = {}, {}, set(), set()
    known = _KNOWN_SPLITS.get(symbol, {}) if kind == "splits" else {}
    dates = set(known)
    clean = set()
    for key, (_, funds) in sources.items():
        ledger = funds.get(symbol, {}).get(kind)
        if not ledger:
            continue
        ledgers[key] = ledger
        left, right = max(first, ledger.first), min(last, ledger.through)
        events = [day for day in ledger.rows if left <= day <= right]
        dates.update(events)
        warnings = []
        if left <= right:
            if ledger.provisional(left, right):
                warnings.append("Confirm scheduled events or resolve receipt flags")
            if kind == "dividends":
                warnings.extend(_cash_gaps(symbol, left, events, right))
        present = {day for day in sessions if left <= day.isoformat() <= right}
        covered.update(present)
        if not warnings:
            clean.update(present)
        if len(present) == len(sessions) and not warnings:
            complete.add(key)
        reports[key] = dict(first=ledger.first, through=ledger.through, ledger_sha256=ledger.sha256,
                            document_sha256=list(ledger.documents or (ledger.sha256,)),
                            sessions=len(present), events=len(events), warnings=warnings)
    conflicts, corroborated = [], 0
    for day in sorted(dates):
        if not first <= day <= last:
            continue
        # Absence *within* a declared interval is an assertion of no event.
        values = {key: item.rows.get(day) for key, item in ledgers.items() if item.first <= day <= item.through}
        unique = {Decimal(v) if v is not None else None for v in values.values()}
        if day in known:
            unique.add(known[day])
        if len(unique) > 1:
            conflicts.append(dict(date=day, values=values, known_ratio=known.get(day)))
            complete.difference_update(values)
        elif len({sources[key][0] for key in values if not reports[key]["warnings"]}) > 1:
            corroborated += 1
    # Report the union of clean, uncontested observations separately. This
    # never substitutes for a single ledger covering the entire interval.
    clean.difference_update(date.fromisoformat(row["date"]) for row in conflicts)
    gaps = _gaps(sessions, covered)
    review = conflicts or any(entry["warnings"] for entry in reports.values())
    status = "REVIEW" if review else "COVERED" if complete else "INCOMPLETE"
    support = _split_support(sessions, clean, ledgers, reports) if kind == "splits" else {}
    return dict(status=status, expected_sessions=len(sessions), uncovered=gaps, sources=reports,
                unverified=_gaps(sessions, clean),
                complete_records=sorted(complete), corroborated_events=corroborated, conflicts=conflicts,
                **support)


def audit_evidence(folders, *, start, through, split_through=None, symbols=_PRIORITY, provider="Marilux"):
    """Screen (start, through], retaining a later split horizon for volume units."""
    selected = panel_symbols(symbols)
    cutoff = through if split_through is None else split_through
    if not max(STARTS[s] for s in selected) <= start < through <= cutoff <= now().astimezone(NEW_YORK).date():
        raise ValueError("Use ordered dates within the selected funds' histories")
    cal = xnys(start, cutoff)
    if any(not cal.is_session(day) for day in (start, through, cutoff)) or cal.session_close(cutoff) > now():
        raise ValueError("Use completed XNYS sessions")
    sources = _sources(folders, provider)
    common, funds, review = set(sources), {}, False
    windows = {kind: [s.date() for s in cal.sessions_in_range(start, end)[1:]]
               for kind, end in (("dividends", through), ("splits", cutoff))}
    for symbol in selected:
        funds[symbol] = {}
        for kind, sessions in windows.items():
            report = _audit(symbol, kind, sessions, sources)
            funds[symbol][kind] = report
            common.intersection_update(report["complete_records"])
            review |= report["status"] == "REVIEW"
    return dict(schema_version=1, status="REVIEW" if review else "COVERED" if common else "INCOMPLETE",
                start=start, through=through, split_through=cutoff, price_provider=provider,
                sources={key: item[0] for key, item in sources.items()}, funds=funds,
                complete_records=sorted(common), research_authorized=False)


def arguments(commands):
    parser = commands.add_parser("action-evidence", help="Check cash and split coverage before acquiring prices")
    parser.add_argument("--events", type=Path, action="append", required=True, help="Issuer or EODHD folder, repeatable")
    parser.add_argument("--provider", choices=("Marilux", "EODHD"), default="Marilux", help="Expected price provider")
    parser.add_argument("--symbols", nargs="+", default=_PRIORITY, choices=tuple(STARTS))
    parser.add_argument("--start", type=date.fromisoformat, required=True, help="Opening close")
    parser.add_argument("--through", type=date.fromisoformat, required=True, help="Final study close")
    parser.add_argument("--split-through", type=date.fromisoformat, help="Later price capture cutoff")


def run(args, home):
    report = audit_evidence(args.events, start=args.start, through=args.through, split_through=args.split_through,
                            symbols=args.symbols, provider=args.provider)
    print(json_bytes(report).decode(), end="")
    if report["status"] != "COVERED":
        raise SystemExit(2)
