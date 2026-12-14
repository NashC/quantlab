"""Build a retrospective close-only panel from pinned, replayed private captures."""

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import action_corrections, research_actions, research_policy, warehouse_pin
from quantlab.codec import digest, json_bytes
from quantlab.etf_qualification import _coverage, _index
from quantlab.history import _blob, verify
from quantlab.history_compare import _window
from quantlab.history_coverage import panel_symbols
from quantlab.history_events import _check_action_window, _discrepancies, _issuer_documents, _ledger, _read_evidence
from quantlab.history_qualification import _adjusted_export, _block_repeated_series, _price_flags
from quantlab.history_sources import _read, member_hashes
from quantlab.pilot_refresh import _receipts


def _issuer_files(folder, manifests, objects):
    sources = [s for m in manifests for s in m["sources"]]
    source, key, ledgers = _read_evidence(folder, dict(provider="Marilux", sources=sources))
    if source != "issuer":
        raise ValueError("Supply reviewed issuer evidence for the independent cash ledger")
    raw = _read(folder / "evidence.json")
    if digest(raw) != key:
        raise ValueError("Evidence changed during qualification")
    members = member_hashes((name, _blob(objects, sha)) for s in sources for name, sha in s["files"].items()
                            if name.lower().endswith(".zip"))
    files = {"evidence.json": raw}
    times = []
    for doc in _issuer_documents(json.loads(raw)):
        name = doc["file"]
        if name not in files:
            files[name] = _read(folder / name)
        if digest(files[name]) != doc["sha256"] or doc["sha256"] in members:
            raise ValueError("Issuer document changed or reuses a price ZIP member")
        times.append(datetime.fromisoformat(doc["received"]))
    return files, ledgers, max(times)


def _references(home, keys, symbols):
    index, cutoff = _index(home, keys)
    selected = {s: index[s] for s in symbols if s in index}
    if not keys or len(keys) != len(set(selected.values())):
        raise ValueError("Each distinct reference must contribute a selected ETF")
    return selected, cutoff


def _scope(snapshot, references, symbols):
    return {(key, s) for s in symbols for key in (snapshot, references.get(s)) if key}


def _current(home, scope):
    return sorted(tip for pair, tip in action_corrections.tips(home).items() if pair in scope)


def check_current(home, report):
    inputs = report["inputs"]
    scope = _scope(inputs["snapshot"], report["reference_by_symbol"], inputs["symbols"])
    if _current(home, scope) != inputs["pins"]:
        raise ValueError("Action decisions changed. Recheck and approve a fresh dataset")


def _supplement(symbol, receipt, reported, ledgers, sessions, blockers):
    """One whole, clean split ledger only. Never join short extracts across gaps."""
    meta = receipt["files"].get(symbol + "-splits.json")
    if not meta or meta["first"] > sessions[1] or meta["through"] < sessions[-1]:
        return False
    issuer = ledgers.get("splits")
    if issuer and issuer.first <= sessions[1] and issuer.through >= sessions[-1]:
        return False
    try:
        _check_action_window(symbol, reported, receipt)
    except ValueError as exc:
        blockers.append(str(exc))
        return False
    candidate = _ledger(meta, reported["splits"], "splits")
    if issuer:
        for day in sessions[1:]:
            if (issuer.first <= day <= issuer.through
                    and Decimal(issuer.rows.get(day, "1")) != Decimal(candidate.rows.get(day, "1"))):
                blockers.append(f"{symbol} split conflicts with issuer on {day}")
                return False
    ledgers["splits"] = candidate
    return True


def _reported_windows(symbol, delivery, sessions, warnings):
    result = {}
    for kind, endpoint in (("dividends", "div"), ("splits", "splits")):
        meta = delivery["files"].get(f"{symbol}-{endpoint}.json")
        result[kind] = {k: meta[k] for k in ("first", "through", "sha256")} if meta else None
        if not meta or meta["first"] > sessions[1] or meta["through"] < sessions[-1]:
            warnings.append(f"{symbol} · Reference {kind} comparison lacks full coverage")
    return result


def assemble(home, events, *, snapshot, references, symbols, start, through, profile,
             reference_splits=False, pins=None, warehouse=None):
    """Return qualification and private artifacts. Only the publication command may release."""
    symbols = list(panel_symbols(symbols))
    objects = home / "history" / "objects"
    primary = verify(home, snapshot, current=True)
    manifests = {snapshot: primary}
    for key in sorted(references):
        manifests[key] = verify(home, key, current=True)
        if manifests[key]["provider"] != "EODHD" or manifests[key]["schema"] != 2:
            raise ValueError("Use core EODHD reference captures")
    if primary["provider"] != "Marilux":
        raise ValueError("Use a paired Marilux capture as the primary")
    if warehouse is None:
        refs, cutoff = _references(home, references, symbols)
    else:
        refs = warehouse_pin.resolve(home, warehouse, references, symbols, start, through, profile, manifests)
        cutoff = min(manifests[key]["through"] for key in references)
    scope = _scope(snapshot, refs, symbols)
    fresh = pins is None
    if fresh:
        pins = _current(home, scope)
    _, sessions = _window(symbols, date.fromisoformat(start), date.fromisoformat(through),
                          min(cutoff, primary["through"]))
    if (start, through) != (sessions[0], sessions[-1]) or type(reference_splits) is not bool:
        raise ValueError("Use canonical ISO dates and a Boolean split option")
    evidence, ledgers, received = _issuer_files(events, manifests.values(), objects)
    times = [received, *(datetime.fromisoformat(m["observed_at_utc"]) for m in manifests.values())]
    receipts = _receipts(objects, primary)
    adjusted = _adjusted_export(objects, primary["sources"])
    data, bars, deliveries = {}, {}, {}
    checks = {s: dict(blockers=[]) for s in symbols}
    blockers, warnings = list(primary["issues"]), []
    for key, manifest in manifests.items():
        data[key] = json.loads(_blob(objects, manifest["normalized_sha256"]))
        bars[key] = {s: [r for r in p["bars"] if start <= r["date"] <= through] for s, p in data[key].items()}
        _block_repeated_series({s: rows for s, rows in bars[key].items() if rows}, checks)
        if key != snapshot:
            source, = manifest["sources"]
            deliveries[key] = json.loads(_blob(objects, source["files"]["receipt.json"]))
            if manifest["issues"]:
                warnings.append(f"Check flagged responses in reference {key}")
    if warehouse is not None:
        blockers.extend(warehouse["pin"]["blockers"])
        times.append(datetime.fromisoformat(warehouse["pin"]["latest_observed_utc"]))
        _block_repeated_series({s: bars[key][s] for s, key in refs.items() if bars[key][s]}, checks)
    decisions = {}
    for tip in pins:
        record = action_corrections.replay(home, tip)
        pair = record["snapshot_sha256"], record["symbol"]
        if pair not in scope or pair in decisions:
            raise ValueError("Unrelated or duplicate correction")
        decisions[pair] = tip
        times.append(datetime.fromisoformat(record["decided_at_utc"]))
        if any(r["status"] != "CONFIRMED" for r in action_corrections.in_scope(record, start, through, through)):
            blockers.append(f"{pair[1]} has open or changed original action terms")

    panel, reference = {}, {}
    for s in symbols:
        detail = checks[s]
        reasons = detail["blockers"]
        rows = bars[snapshot].get(s, [])
        detail["coverage"] = _coverage(rows, sessions)
        detail["retrieval"] = receipts.get(s)
        if not detail["retrieval"]:
            reasons.append("Missing reviewed raw and adjusted retrieval receipts")
        if detail["coverage"]["status"] != "PASS":
            reasons.append("Incomplete or unexpected primary sessions")
        if rows:
            terminal = data[snapshot][s]["bars"][-1]
            paired = rows if terminal == rows[-1] else [*rows, terminal]
            flags = _price_flags(s, paired, adjusted, primary["through"])
            if flags or terminal["date"] != primary["through"]:
                reasons.append("Paired adjustment or terminal anchor failed")
            detail["price_flags"] = flags
        terms = dict(ledgers.get(s, {}))
        reported = None
        windows = None
        detail["reference_splits_used"] = False
        if s in refs:
            key = refs[s]
            reference[s] = bars[key][s]
            reported = data[key][s]
            windows = _reported_windows(s, deliveries[key], sessions, warnings)
            detail["reference_action_windows"] = windows
            info = manifests[key]["funds"][s]["evidence"]
            detail["reference_receipt"] = info
            if info["flagged_responses"] or info["receipt_review"]:
                reasons.append("Reference receipt requires review for this fund")
            elif reference_splits and _supplement(s, deliveries[key], reported, terms, sessions, reasons):
                detail["reference_splits_used"] = True
                warnings.append(f"{s} uses EODHD split evidence. Confirm independence from Marilux")
        else:
            reasons.append("Missing EODHD price reference")
        if rows and data[snapshot][s]["actions"] != "missing":
            embedded = data[snapshot][s]
            differences = []
            for kind, ledger in terms.items():
                observed = {d: v for d, v in ledger.rows.items() if start < d <= through}
                differences.extend(_discrepancies(embedded, kind, observed, sessions[1], through))
            if differences:
                detail["embedded_action_differences"] = differences
                reasons.append("Embedded action terms conflict with the selected ledgers")
        result = research_actions.reconstruct(s, rows, terms, reported=reported, reported_windows=windows)
        panel[s] = result["rows"]
        detail["actions"] = result["diagnostics"]
        reasons.extend(result["blockers"])
        blockers.extend(f"{s} · {reason}" for reason in reasons)
        warnings.extend(f"{s} · {reason}" for reason in result["warnings"])
    report = research_policy.assess(panel, reference, profile=profile, blockers=blockers, warnings=warnings)
    inputs = dict(snapshot=snapshot, references=sorted(references), symbols=symbols, start=start,
                  through=through, profile=profile, reference_splits=reference_splits, pins=pins)
    if warehouse is not None:
        inputs["warehouse"] = warehouse
    values = dict(panel=panel, reference={s: [dict(date=r["date"], close=r["close"],
                  adjusted_close=r["adjusted_close"]) for r in rows] for s, rows in reference.items()})
    files = {k: json_bytes(v) for k, v in values.items()}
    report.update(schema=1, purpose="retrospective_close_qualification", inputs=inputs,
                  research_authorized=False, reference_by_symbol=refs, funds=checks,
                  latest_input_utc=max(times).isoformat(), calendar="XNYS", sessions=len(sessions),
                  normalized={k: m["normalized_sha256"] for k, m in manifests.items()},
                  evidence={name: digest(raw) for name, raw in evidence.items()},
                  artifacts={name: digest(raw) for name, raw in files.items()})
    if fresh:
        check_current(home, report)
    return report, values, {**files, **{"issuer/" + name: raw for name, raw in evidence.items()}}


def rebuild(home, report):
    """Restore only pinned documents. A later issuer download must never change replay."""
    with TemporaryDirectory() as tmp:
        for name, sha in report["evidence"].items():
            if not name or Path(name).name != name or name == "..":
                raise ValueError("Invalid archived issuer filename")
            with (Path(tmp) / name).open("xb") as target:
                target.write(_blob(home / "history" / "objects", sha))
        actual, values, _ = assemble(home, Path(tmp), **report["inputs"])
    if json_bytes(actual) != json_bytes(report):
        raise ValueError("Qualification changed on replay")
    for key, sha in report["artifacts"].items():
        if _blob(home / "history" / "objects", sha) != json_bytes(values[key]):
            raise ValueError("Research dataset differs from replay")
    return values
