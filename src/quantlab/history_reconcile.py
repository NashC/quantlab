"""Review multiple private deliveries without pooling their prices, actions or eligibility."""

from copy import deepcopy
from datetime import date
from itertools import pairwise

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _diagnostics, _publish
from quantlab.history_coverage import STARTS
from quantlab.history_events import _check, _read_evidence
from quantlab.history_inventory import _build, _delivery_files, _replay, _review
from quantlab.history_qualification import _price_flags, qualify
from quantlab.history_validation import validate_history
from quantlab.records import now


def _cash_screen(bars, sessions, independent):
    """Conditional diagnostics on known cash dates without certified split coverage."""
    cash = independent.get("dividends")
    if not cash:
        return None
    splits = independent.get("splits")
    dates = {row["date"] for row in bars}
    targets = {day for day in cash.rows if sessions[0] < day <= sessions[-1]
               and not (splits and splits.first <= day <= splits.through and not splits.review)}
    if not targets:
        return None
    usable = {day for previous, day in pairwise(sessions)
              if day in targets and previous in dates and day in dates
              and not (splits and day in splits.rows)}
    flags = []
    if usable:
        payouts = [dict(date=day, amount=cash.rows[day]) for day in sorted(usable)]
        checks = validate_history(bars, payouts, [])
        # Only inspect the targeted adjacent intervals. All other dates, maxima
        # and any overall status are meaningless with incomplete action records.
        labels = _diagnostics(dict(bars=bars, dividends=payouts, splits=[], actions="conditional"), checks)
        flags = [dict(flag, diagnostic=labels.get(flag["date"])) for flag in checks["flags"]
                 if flag["date"] in usable]
    return dict(assumption="no_simultaneous_split", checked=sorted(usable), skipped=sorted(targets - usable),
                provisional=sorted(usable.intersection(cash.scheduled_dates or (usable if cash.review else ()))),
                flags=flags)


def _paired(symbol, fund, prices, sessions, independent):
    """Only compare usable prices from this delivery, on the actual common calendar."""
    raw, adj = prices["raw"], prices["adj"]
    invalid = set(fund["raw"]["invalid_bars"]) | set(fund["adj"]["invalid_bars"])
    bars = [dict(date=day, **raw[symbol, day], adjusted_close=adj[symbol, day]["close"])
            for day in sessions if day not in invalid and (symbol, day) in raw and (symbol, day) in adj]
    if len(bars) != fund["window_pairs"]["sessions"]:
        raise ValueError("Inconsistent staged session count")
    panel = dict(bars=bars, actions="missing", dividends=[], splits=[])
    actions = _check(symbol, panel, independent, sessions, "Marilux") if bars else None
    # Staging supplies no retrieval timestamp. Never assert the terminal price anchor.
    return dict(price_flags=_price_flags(symbol, bars, adj, None), independent_events=actions,
                conditional_cash=_cash_screen(bars, sessions, independent))


def _snapshot(report):
    result = {}
    for symbol, fund in report["funds"].items():
        detail = report["current_assessment"]["funds"][symbol]
        checks = detail["validation"] or {}
        flags = [dict(row, diagnostic=detail["cash_diagnostics"].get(row["date"]))
                 for row in checks.get("flags", []) if report["start"] < row["date"] <= report["through"]]
        result[symbol] = dict(status=fund["status"], blockers=fund["blockers"],
                              price_flags=fund["price_flags"], validation_flags=flags,
                              independent_events=report["independent_events"]["funds"][symbol],
                              missing=sum(g["sessions"] for g in report["panel"]["gaps_by_symbol"][symbol]))
    return dict(snapshot=report["verified_snapshot"], status=report["status"], funds=result,
                funds_passing=report["funds_passing"], blockers=report["blockers"],
                common_returns=report["panel"]["common_returns"])


def reconcile(home, snapshot, inventories=(), folders=(), through=None, evidence=None):
    """Preflight all inputs before publishing any new, individually replayable inventories."""
    if not 1 <= len(inventories) + len(folders) <= 20:
        raise ValueError("Supply between one and twenty separate deliveries")
    if folders and through is None:
        raise ValueError("New deliveries require an explicit --through cutoff")
    if len(set(inventories)) != len(inventories):
        raise ValueError("Repeated inventory ID")
    report = qualify(home, snapshot, evidence=evidence)
    if through is not None and through.isoformat() != report["through"]:
        raise ValueError("Delivery cutoff differs from snapshot")
    start, end = date.fromisoformat(report["start"]), date.fromisoformat(report["through"])
    if start >= end:
        raise ValueError("Reconciliation requires at least two shared sessions")
    sessions = [day.date().isoformat() for day in xnys(start, end).sessions_in_range(start, end)]
    sources = _read_evidence(evidence, report["current_assessment"])
    pending, deliveries, seen = [], {}, set()

    def inspect(key, files, manifest, ledgers, prices):
        identity = tuple(sorted(manifest["files"].values()))
        if identity in seen:
            raise ValueError("Duplicate delivery contents")
        seen.add(identity)
        review = _review(key, files, deepcopy(manifest), ledgers, report, sources)
        for symbol, fund in review["funds"].items():
            if fund["raw"] and fund["adj"]:
                fund["reconciliation"] = _paired(symbol, fund, prices, sessions, sources[2].get(symbol, {}))
        deliveries[key] = review

    for key in inventories:
        inspect(key, *_replay(home, key, report))
    for folder in folders:
        files = _delivery_files(folder)
        manifest, ledgers, prices = _build(files, end, now())
        key = digest(json_bytes(manifest))
        inspect(key, files, manifest, ledgers, prices)
        pending.append((manifest, files))

    baseline = _snapshot(report)
    queue = {}
    for symbol, fund in baseline["funds"].items():
        per_delivery = {key: entry["funds"][symbol] for key, entry in deliveries.items()}
        complete = sorted(key for key, item in per_delivery.items()
                          if item["window_pairs"]["sessions"] == len(sessions))
        if fund["missing"] == 0:
            action = "Review snapshot blockers" if fund["blockers"] else "Retain verified capture"
        elif complete:
            action = "Review staged pair and provenance"
        else:
            action = "Acquire matched raw and adjusted prices"
        queue[symbol] = dict(next_action=action, complete_staged_windows=complete)
    result = dict(schema=1, purpose="acquisition_review_only", research_authorized=False,
                  start=report["start"], through=report["through"], expected_sessions=len(sessions),
                  evidence_sha256=sources[1], baseline=baseline, queue=queue, deliveries=deliveries)
    for manifest, files in pending:
        _publish(home, "inventories", manifest, [files])
    return result


def markdown(report):
    baseline = report["baseline"]
    lines = ["# Historical price acquisition", "",
             f'{report["start"]} through {report["through"]} · {report["expected_sessions"]:,} expected sessions',
             "", f'**Snapshot {baseline["status"]}** · {baseline["funds_passing"]} of {len(STARTS)} funds pass. '
             f'{baseline["common_returns"]:,} common returns. Research remains unauthorized.',
             "", f'Snapshot `{baseline["snapshot"]}`', "", f'Independent evidence `{report["evidence_sha256"] or "absent"}`',
             "", "Staged files remain separate. A complete window counts usable paired dates only.",
             "", "| ETF | Snapshot missing | Price and validation flags | Next step |", "|---|---:|---:|---|"]
    for symbol in STARTS:
        row = baseline["funds"][symbol]
        count = len(row["validation_flags"]) + len(row["price_flags"])
        lines.append(f'| {symbol} | {row["missing"]:,} | {count} | {report["queue"][symbol]["next_action"]} |')
    lines.append("")
    for symbol in STARTS:
        row = baseline["funds"][symbol]
        for flag in row["validation_flags"] + row["price_flags"]:
            note = (flag.get("diagnostic") or "").replace("_", " ")
            value = f' · {flag["gap_bp"]} bp' if "gap_bp" in flag else ""
            lines.append(f'- {symbol} · {flag["date"]} · {flag["reason"].replace("_", " ")}{value}'
                         + (f" · {note}" if note else ""))
    for key, delivery in sorted(report["deliveries"].items()):
        lines.extend(["", f"## Delivery `{key}`", "", f'Inventoried {delivery["observed_at_utc"]} · '
                      f'{len(delivery["files"])} files', "",
                      "| ETF | Usable raw | Usable adjusted | Pairs | Adjacent returns | Cash matched / compared |",
                      "|---|---:|---:|---:|---:|---:|"])
        notes = []
        for symbol, fund in sorted(delivery["funds"].items()):
            if not any(fund[k] for k in ("raw", "adj", "dividends")):
                continue
            raw, adj = [f'{fund[k]["window_usable"]:,}' if fund[k] else "—" for k in ("raw", "adj")]
            pair, cash = fund["window_pairs"], fund["dividends"] or {}
            match = "—"
            if "compared" in cash:
                match = f'{cash["matched"]} / {cash["compared"]}'
                if cash["requires_review"]:
                    match += f' ({cash["provisional_matches"]} provisional)'
                for flag in cash["flags"]:
                    notes.append(f'- {symbol} · {flag["date"]} · {flag["reason"].replace("_", " ")} '
                                 f'· provider {flag["reported"] or "—"} · independent {flag["independent"] or "—"}')
            elif cash:
                match = "Unverified"
            lines.append(f'| {symbol} | {raw} | {adj} | {pair["sessions"]:,} | {pair["adjacent_returns"]:,} | {match} |')
            for mode in ("raw", "adj"):
                span = fund[mode]
                if span and (span["invalid_bars"] or span["unexpected_rows"]):
                    notes.append(f'- {symbol} · {mode} · {len(span["invalid_bars"])} invalid bars and '
                                 f'{span["unexpected_rows"]} unexpected rows in the full file')
            checks = fund.get("reconciliation")
            if checks:
                events = checks["independent_events"]
                status = events["status"] if events else "UNVERIFIED"
                notes.append(f'- {symbol} · {len(checks["price_flags"])} OHLC flags · independent events {status}')
                screen = checks["conditional_cash"]
                if screen:
                    notes.append(f'- {symbol} · Assuming no simultaneous split, checked {len(screen["checked"])} '
                                 f'cash dates and skipped {len(screen["skipped"])}. '
                                 f'{len(screen["provisional"])} checked dates are provisional.')
                    for flag in screen["flags"]:
                        notes.append(f'  - {flag["date"]} · {flag["reason"].replace("_", " ")}'
                                     + (f' · {flag["gap_bp"]} bp' if "gap_bp" in flag else ""))
        lines.extend(["", *notes])
    return "\n".join(lines).rstrip() + "\n"
