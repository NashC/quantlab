"""Shared offline ETF acquisition checks. No network requests or study permissions."""

import json
import tomllib
from collections import defaultdict
from datetime import date

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _writer, verify
from quantlab.history_coverage import STARTS, _gaps, panel_symbols
from quantlab.history_inventory import _replay
from quantlab.history_sources import _label, _members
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
            if manifest["provider"] == "Marilux":
                files = {name: _blob(root / "objects", sha) for name, sha in group["files"].items()}
                names = _export_names(tomllib.loads(files["bundle.toml"].decode()))
                hashes, _ = _members_by_symbol(files, dict(zip(names, ("raw", "adj"), strict=True)))
            for symbol in symbols.intersection(group["symbols"]):
                days = {r["date"] for r in panels[symbol]["bars"]}
                yield symbol, dict(provider=manifest["provider"], origin="snapshot", id=key,
                                   through=manifest["through"], review=manifest["funds"][symbol]["status"],
                                   members=hashes.get(symbol, {})), days, days, set()
    for key in _keys(root, "inventories"):
        files, manifest, _, prices = _replay(home, key, None)
        modes = {name: "raw" if "_day_raw_" in name else "adj" for name in files if name.endswith(".zip")}
        members, matched = _members_by_symbol(files, modes)
        for symbol in symbols.intersection(members):
            raw, adj = ({d for s, d in prices[mode] if s == symbol} for mode in ("raw", "adj"))
            invalid = {d for mode in ("raw", "adj") for d in
                       (manifest["funds"][symbol][mode] or {}).get("invalid_bars", [])}
            yield symbol, dict(provider="Marilux", origin="inventory", id=key, through=manifest["through"],
                               matched_group=symbol in matched and raw == adj,
                               review="UNQUALIFIED", members=members[symbol]), raw, adj, invalid


def _open(root):
    entries = {key: json.loads(_blob(root / _REQUESTS, key)) for key in _keys(root, _REQUESTS)}
    closed = {v["request"] for v in entries.values() if v["kind"] == "closed"}
    return {k: v for k, v in entries.items() if v["kind"] == "request" and k not in closed}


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
    for s, item, raw, adj, invalid in _sources(home, set(selected)):
        window = expected[s]
        days = {d.isoformat() for d in window}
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
    for fund in funds.values():
        primary = [r for r in fund["sources"] if r["provider"] == "EODHD"]
        checks = [r for r in fund["sources"] if r["provider"] == "Marilux"]
        fund["eodhd_complete"] = [r["id"] for r in primary if not r["gaps"]]
        if any(not r["gaps"] for r in checks):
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
    return dict(schema=1, purpose="acquisition_inventory", primary="EODHD", start=start.isoformat(),
                through=through.isoformat(), funds=funds, duplicate_members=duplicate_members,
                research_authorized=False, download_authorized=False)


def reserve(home, requested, reason):
    """Serialize planning with archive publication and concurrent sessions on the same home."""
    _directory(home / "history")
    with _writer(home, _REQUESTS) as folder:
        symbols = requested["symbols"]
        report = inventory(home, symbols, date.fromisoformat(requested["start"]),
                           date.fromisoformat(requested["through"]))
        if any(f["marilux"] != "NO_COMPARISON" for f in report["funds"].values()):
            return None, report
        if not reason or not reason.strip():
            return None, report
        entry = dict(kind="request", symbols=symbols, start=requested["start"], through=requested["through"],
                     plan_sha256=digest(json_bytes(requested)), verification_reason=reason.strip(),
                     created_utc=now().isoformat())
        key = digest(json_bytes(entry))
        record(folder / key, entry)
        return key, report


def close_request(home, key):
    with _writer(home, _REQUESTS) as folder:
        if key not in _open(folder.parent):
            raise ValueError("Expected an open verification request ID")
        entry = dict(kind="closed", request=key, closed_utc=now().isoformat())
        record(folder / digest(json_bytes(entry)), entry)
        return entry
