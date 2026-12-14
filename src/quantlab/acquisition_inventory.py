"""Shared offline ETF acquisition checks. No network requests or study permissions."""

import json
import re
import tomllib
from collections import defaultdict
from datetime import date, datetime, timedelta

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _writer, verify
from quantlab.history_acquisition import plan
from quantlab.history_coverage import STARTS, _gaps, panel_symbols
from quantlab.history_inventory import _replay
from quantlab.history_qualification import _adjusted_export, _price_flags
from quantlab.history_sources import _json, _label, _members
from quantlab.ingest import _export_names, _export_rows
from quantlab.records import now, record

_REQUESTS = "acquisition-requests"


def _keys(root, collection):
    folder = root / collection
    if not folder.exists() and not folder.is_symlink():
        return []
    return sorted(p.name for p in _directory(folder).iterdir() if p.name != ".DS_Store")


def _members_by_symbol(files, modes):
    # ZIP filenames, ticker groupings and compression can change on repeat downloads.
    result = defaultdict(dict)
    groups = defaultdict(dict)
    for name, mode in modes.items():
        members = set()
        for member, data in _members(name, files[name]):
            per_symbol = name.lower().endswith(".zip")
            _, rows = _export_rows(member, data, per_symbol=per_symbol, symbols=STARTS)
            symbols = {next(rows)[2]} if per_symbol else {row[2] for row in rows}
            members.update(symbols)
            for symbol in symbols:
                result[symbol][mode] = digest(data)
        label = _label(name, mode)
        for symbol in members:
            groups[symbol][mode] = (members, label[2:] if label else None)
    matched = {s for s, group in groups.items() if len(group) == 2 and group["raw"] == group["adj"]}
    return result, matched


def _sources(home, symbols):
    root = home / "history"
    for key in _keys(root, "snapshots"):
        header = json.loads(_blob(root / "snapshots", key))
        if not symbols.intersection(s for group in header["sources"] for s in group["symbols"]):
            continue
        manifest = verify(home, key, current=True)
        panels = json.loads(_blob(root / "objects", manifest["normalized_sha256"]))
        for group in manifest["sources"]:
            hashes = {}
            adjusted = None
            if manifest["provider"] == "Marilux":
                adjusted = _adjusted_export(root / "objects", [group])
                files = {name: _blob(root / "objects", sha) for name, sha in group["files"].items()}
                names = _export_names(tomllib.loads(files["bundle.toml"].decode()))
                hashes, _ = _members_by_symbol(files, dict(zip(names, ("raw", "adj"), strict=True)))
            for symbol in symbols.intersection(group["symbols"]):
                bars = panels[symbol]["bars"]
                days = {r["date"] for r in bars}
                flags = [] if adjusted is None else _price_flags(symbol, bars, adjusted, manifest["through"])
                if adjusted is not None and manifest["through"] not in days:
                    flags.append(dict(date=manifest["through"], reason="missing_terminal_session"))
                yield symbol, dict(provider=manifest["provider"], origin="snapshot", id=key,
                                   through=manifest["through"], review=manifest["funds"][symbol]["status"],
                                   adjustment_flags=flags, members=hashes.get(symbol, {})), days, days, set()
    for key in _keys(root, "inventories"):
        files, manifest, _, prices = _replay(home, key, None)
        modes = {name: "raw" if "_day_raw_" in name else "adj" for name in files if name.endswith(".zip")}
        members, matched = _members_by_symbol(files, modes)
        for symbol in symbols.intersection(members):
            raw, adj = ({d for s, d in prices[mode] if s == symbol} for mode in ("raw", "adj"))
            invalid = {d for mode in ("raw", "adj") for d in
                       (manifest["funds"][symbol][mode] or {}).get("invalid_bars", [])}
            paired = symbol in matched and raw == adj
            flags = []
            if paired:
                bars = [dict(date=d, **prices["raw"][symbol, d]) for d in sorted(raw - invalid)]
                flags = _price_flags(symbol, bars, prices["adj"], manifest["through"])
                if manifest["through"] not in raw - invalid:
                    flags.append(dict(date=manifest["through"], reason="missing_terminal_session"))
            yield symbol, dict(provider="Marilux", origin="inventory", id=key, through=manifest["through"],
                               matched_group=paired, adjustment_flags=flags,
                               review="UNQUALIFIED", members=members[symbol]), raw, adj, invalid


def _timestamp(text):
    stamp = datetime.fromisoformat(text)
    if stamp.utcoffset() != timedelta(0) or stamp > now():
        raise ValueError("Invalid verification request time")
    return stamp


def _open(root):
    requests, closed = {}, {}
    for key in _keys(root, _REQUESTS):
        row = _json(_blob(root / _REQUESTS, key))
        if row["kind"] == "request":
            if (set(row) != {"kind", "symbols", "start", "through", "plan_sha256",
                             "verification_reason", "created_utc"}
                    or not isinstance(row["symbols"], list)
                    or not 1 <= len(row["symbols"]) <= 5
                    or list(panel_symbols(row["symbols"])) != row["symbols"]
                    or not isinstance(row["plan_sha256"], str) or not re.fullmatch("[0-9a-f]{64}", row["plan_sha256"])
                    or not isinstance(row["verification_reason"], str) or not row["verification_reason"].strip()
                    or not date(2003, 9, 10) <= date.fromisoformat(row["start"]) <= date.fromisoformat(row["through"])
                    or any(date.fromisoformat(row[k]).isoformat() != row[k] for k in ("start", "through"))):
                raise ValueError("Invalid verification request")
            _timestamp(row["created_utc"])
            requests[key] = row
        elif row["kind"] == "closed" and set(row) == {"kind", "request", "closed_utc"}:
            if row["request"] in closed:
                raise ValueError("Repeated verification request closure")
            closed[row["request"]] = _timestamp(row["closed_utc"])
        else:
            raise ValueError("Unexpected verification request record")
    for key, stamp in closed.items():
        if key not in requests or stamp < _timestamp(requests[key]["created_utc"]):
            raise ValueError("Unmatched or out-of-order verification request closure")
        del requests[key]
    return requests


def inventory(home, symbols, start, through):
    """Report each delivery separately. Existing quotes never establish study eligibility."""
    selected = panel_symbols(symbols)
    if not date(2003, 9, 10) <= start <= through or through < max(STARTS.values()) or through.year > 2100:
        raise ValueError("Use a supported historical price window")
    calendar = xnys(start, through)
    if not calendar.is_session(through):
        raise ValueError("Use a session cutoff")
    root = _directory(home / "history")
    expected = {s: [d.date() for d in calendar.sessions_in_range(max(start, STARTS[s]), through)]
                for s in selected}
    funds = {s: dict(expected=len(days), sources=[], open_requests=[]) for s, days in expected.items()}
    repeats = defaultdict(list)
    # Uncovered dates help narrow a new request. They never supply a combined price path.
    present = {s: {"raw": set(), "adjusted": set()} for s in selected}
    for s, item, raw, adj, invalid in _sources(home, set(selected)):
        window = expected[s]
        days = {d.isoformat() for d in window}
        if item["provider"] == "Marilux":
            present[s]["raw"].update(raw & days)
            present[s]["adjusted"].update(adj & days)
        usable = (raw & adj & days) - invalid if item.get("matched_group", True) else set()
        item.update(raw=len(raw & days), adjusted=len(adj & days), paired=len(usable),
                    gaps=_gaps(window, {date.fromisoformat(d) for d in usable}))
        funds[s]["sources"].append(item)
        for mode, sha in item["members"].items():
            repeats[s, mode, sha].append(item["id"])
    for key, entry in _open(root).items():
        if entry["through"] >= start.isoformat() and entry["start"] <= through.isoformat():
            for s in set(selected).intersection(entry["symbols"]):
                funds[s]["open_requests"].append(key)
    for symbol, fund in funds.items():
        primary = [r for r in fund["sources"] if r["provider"] == "EODHD"]
        checks = [r for r in fund["sources"] if r["provider"] == "Marilux"]
        fund["eodhd_complete"] = [r["id"] for r in primary if not r["gaps"]]
        fund["unarchived"] = {mode: _gaps(expected[symbol], {date.fromisoformat(d) for d in days})
                              for mode, days in present[symbol].items()}
        fund["comparison_ids"] = [r["id"] for r in checks if not r["gaps"] and not r.get("adjustment_flags")]
        if fund["comparison_ids"]:
            status = "REUSE_FOR_REVIEW"
        elif fund["open_requests"]:
            status = "ALREADY_REQUESTED"
        elif any(r["raw"] or r["adjusted"] for r in checks):
            status = "REVIEW_OVERLAP"
        else:
            status = "NO_COMPARISON"
        fund["marilux"] = status
    duplicate_members = [dict(symbol=s, mode=mode, sha256=sha, records=keys)
                         for (s, mode, sha), keys in sorted(repeats.items()) if len(keys) > 1]
    common = sorted(set.intersection(*(set(f["comparison_ids"]) for f in funds.values())))
    return dict(schema=2, purpose="acquisition_inventory", primary="EODHD", start=start.isoformat(),
                common_comparison_ids=common,
                through=through.isoformat(), funds=funds, duplicate_members=duplicate_members,
                research_authorized=False, download_authorized=False)


def _scope(requested):
    symbols = requested["symbols"]
    start, through = (date.fromisoformat(requested[k]) for k in ("start", "through"))
    if json_bytes(requested) != json_bytes(plan(symbols, start, through)):
        raise ValueError("Use the original plan for the exact symbols, settings and window")
    return symbols, start, through


def reserve(home, requested, reason):
    """Serialize planning with archive publication and concurrent sessions on the same home."""
    symbols, start, through = _scope(requested)
    _directory(home / "history")
    with _writer(home, _REQUESTS) as folder:
        report = inventory(home, symbols, start, through)
        if any(f["marilux"] != "NO_COMPARISON" for f in report["funds"].values()):
            return None, report
        if not isinstance(reason, str) or not reason.strip():
            return None, report
        entry = dict(kind="request", symbols=symbols, start=requested["start"], through=requested["through"],
                     plan_sha256=digest(json_bytes(requested)), verification_reason=reason.strip(),
                     created_utc=now().isoformat())
        key = digest(json_bytes(entry))
        record(folder / key, entry)
        return key, report


def check_request(home, key, requested):
    """Recheck the saved plan and the current archive immediately before using a reservation."""
    root = _directory(home / "history")
    symbols, start, through = _scope(requested)
    with _writer(home, _REQUESTS):
        entry = _open(root).get(key)
        if not entry or digest(json_bytes(requested)) != entry["plan_sha256"] or any(
                requested[k] != entry[k] for k in ("symbols", "start", "through")):
            raise ValueError("Expected an open request and its original plan")
        report = inventory(home, symbols, start, through)
        overlaps = [s for s, f in report["funds"].items()
                    if f["open_requests"] != [key] or any(r["provider"] == "Marilux"
                        and (r["raw"] or r["adjusted"]) for r in f["sources"])]
        return dict(request=key, status="BLOCKED" if overlaps else "OPEN", overlaps=overlaps,
                    inventory=report, research_authorized=False, download_authorized=False)


def close_request(home, key):
    _directory(home / "history")
    with _writer(home, _REQUESTS) as folder:
        if key not in _open(folder.parent):
            raise ValueError("Expected an open verification request ID")
        entry = dict(kind="closed", request=key, closed_utc=now().isoformat())
        record(folder / digest(json_bytes(entry)), entry)
        return entry
