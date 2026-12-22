"""Shared offline ETF acquisition checks. No network requests or study permissions."""

import json
import re
import tomllib
from collections import defaultdict
from datetime import date, datetime, timedelta

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _writer, verify
from quantlab.history_acquisition import plan, scan
from quantlab.history_coverage import STARTS, _gaps, panel_symbols
from quantlab.history_inventory import _replay
from quantlab.history_qualification import _adjusted_export, _price_flags
from quantlab.history_sources import _json, _label, _members
from quantlab.ingest import _export_names, _export_rows
from quantlab.pilot_refresh import _receipts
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


def _valid_replacement(data):
    if not isinstance(data, dict) or set(data) != {"snapshot", "audit_sha256", "audit_through", "overlap_ids"}:
        return False
    try:
        through = date.fromisoformat(data["audit_through"]).isoformat()
    except (TypeError, ValueError):
        return False
    keys = data["overlap_ids"]
    return (isinstance(keys, list) and data["snapshot"] in keys and through == data["audit_through"]
            and all(isinstance(k, str) and re.fullmatch("[0-9a-f]{64}", k) for k in [*keys, data["audit_sha256"]])
            and keys == sorted(set(keys)))


def _bind_replacement(audit, requested):
    error = "Supply the complete saved Marilux provenance report for --replace-unreceipted"
    if (not isinstance(audit, dict) or audit.get("purpose") != "marilux_provenance"
            or type(audit.get("schema")) is not int or audit["schema"] != 1
            or not isinstance(audit.get("replacement"), dict) or not isinstance(audit.get("files"), dict)
            or not isinstance(audit.get("blockers"), list) or not isinstance(audit.get("symbols"), list)
            or not isinstance(audit.get("group_symbols"), list)):
        raise ValueError(error)
    if (audit["symbols"] != requested["symbols"] or audit["group_symbols"] != requested["symbols"]
            or audit.get("start") != requested["start"]):
        raise ValueError("Replacement requires the full original group and audited start")
    binding = dict(snapshot=audit.get("snapshot"), audit_sha256=digest(json_bytes(audit)),
                   audit_through=audit.get("through"), overlap_ids=audit["replacement"].get("overlap_ids"))
    if not _valid_replacement(binding):
        raise ValueError(error)
    return binding


def _open(root):
    requests, closed = {}, {}
    for key in _keys(root, _REQUESTS):
        row = _json(_blob(root / _REQUESTS, key))
        if row["kind"] == "request":
            if (set(row) - {"replacement"} != {"kind", "symbols", "start", "through", "plan_sha256",
                             "verification_reason", "created_utc"}
                    or "replacement" in row and not _valid_replacement(row["replacement"])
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


def _overlap_ids(report):
    return sorted({r["id"] for f in report["funds"].values() for r in f["sources"]
                   if r["provider"] == "Marilux" and (r["raw"] or r["adjusted"])})


def provenance(home, snapshot, symbols, start, through, *, downloads=None, chrome_history=None):
    """Audit one paired source against all deliveries in the shared archive, without changing it."""
    report = inventory(home, symbols, start, through)
    return _provenance(home, snapshot, report, downloads, chrome_history)


def _provenance(home, snapshot, report, downloads=None, chrome_history=None, *, own_request=None):
    root = home / "history"
    selected = sorted(report["funds"])
    # inventory has replayed every relevant snapshot and staged delivery. Pin originals
    # by BOTH filename and complete ZIP digest, never by equivalent CSVs or observations.
    manifest = _json(_blob(root / "snapshots", snapshot))
    groups = [s for s in manifest["sources"] if set(selected) <= set(s["symbols"])]
    if manifest["provider"] != "Marilux" or len(groups) != 1:
        raise ValueError("Select symbols from a single Marilux source group")
    group, cutoff = groups[0], manifest["through"]
    config = tomllib.loads(_blob(root / "objects", group["files"]["bundle.toml"]).decode())
    names = _export_names(config)
    originals = {name: group["files"][name] for name in names}
    matched = []
    observed = dict.fromkeys(names, datetime.fromisoformat(manifest["observed_at_utc"]))
    copies = {(r["origin"], r["id"]) for f in report["funds"].values() for r in f["sources"]
              if r["provider"] == "Marilux" and r["id"] != snapshot
              and (r["origin"] == "inventory" or chrome_history is not None)}
    for origin, key in sorted(copies):
        if origin == "inventory":
            delivery = _json(_blob(root / "inventories", key))
            if delivery["through"] != cutoff:
                continue
            if originals.items() <= delivery["files"].items():
                matched.append(key)
            groups_with_files = [delivery["files"]]
        else:
            delivery = _json(_blob(root / "snapshots", key))
            groups_with_files = [source["files"] for source in delivery["sources"]]
        # Each earlier copy limits the possible completion of its own ZIP.
        stamp = datetime.fromisoformat(delivery["observed_at_utc"])
        for name, sha in originals.items():
            if any(files.get(name) == sha for files in groups_with_files):
                observed[name] = min(observed[name], stamp)

    receipt_id = group["files"].get("acquisition.json")
    receipt = _json(_blob(root / "objects", receipt_id)) if receipt_id else None
    files = {name: dict(sha256=sha, retrieved_at_utc=None) for name, sha in originals.items()}
    status, blockers = "BLOCKED", []
    if receipt:
        # Legacy unplanned receipts also need the group and coverage checks
        # used by the research builder, beyond validating the ZIP digests.
        _receipts(root / "objects", manifest)
        status = "RECEIPTED"
        files = {name: receipt["files"][name] for name in names}
    if (chrome_history is None) != (downloads is None):
        raise ValueError("Supply both --downloads and --chrome-history for an original transfer check")
    if chrome_history is not None:
        draft, _ = scan(downloads, group["symbols"], date.fromisoformat(cutoff), chrome_history)
        if draft["issues"] or {k: v["sha256"] for k, v in draft["files"].items()} != originals:
            raise ValueError("Original downloads differ from the archived pair or failed scanning")
        times = {k: datetime.fromisoformat(v["retrieved_at_utc"]) for k, v in draft["files"].items()}
        if (any(times[k] > observed[k] for k in names) or len({t.astimezone(NEW_YORK).date() for t in times.values()}) != 1
                or receipt and any(times[k] != datetime.fromisoformat(files[k]["retrieved_at_utc"]) for k in names)):
            raise ValueError("Transfer records conflict with the archive or span multiple New York days")
        if not receipt:
            files, status = draft["files"], "RECOVERABLE"
    if not receipt:
        blockers.append("Missing reviewed acquisition receipt for the original pair")
        blockers.extend(f"Missing actual UTC completion for {name}" for name in names
                        if files[name]["retrieved_at_utc"] is None)
    if snapshot not in report["common_comparison_ids"]:
        blockers.append("No complete paired comparison in the selected snapshot for this window")

    alternatives = sorted(set(report["common_comparison_ids"]) - {snapshot, *matched})
    reservations = sorted({k for f in report["funds"].values() for k in f["open_requests"] if k != own_request})
    reasons = []
    if status != "BLOCKED":
        reasons.append("Review the available receipt or transfer evidence")
    if alternatives:
        reasons.append("Inspect other complete deliveries before requesting another pair")
    if reservations:
        reasons.append("Overlapping request already open")
    if selected != group["symbols"] or snapshot not in report["common_comparison_ids"]:
        reasons.append("Replacement requires the full group and a complete original comparison")
    if receipt:
        action = "Use the archived receipt for provenance. Check price and action evidence separately."
    elif status == "RECOVERABLE":
        action = "Review and prepare the original pair with the matched Chrome records. Preserve the earlier snapshot."
    elif reasons:
        action = reasons[0]
    else:
        action = ("Seek original transfer records. If unavailable, review other blockers before planning "
                  "a free replacement. A new receipt cannot resolve missing corporate actions.")
    return dict(schema=1, purpose="marilux_provenance", snapshot=snapshot, symbols=selected,
                start=report["start"], through=report["through"], capture_through=cutoff,
                group_symbols=group["symbols"], files=files, matched_inventory_ids=matched,
                settings=config["settings"], bundle_sha256=group["files"]["bundle.toml"],
                acquisition_sha256=receipt_id,
                time_source=receipt["time_source"] if receipt else ("chrome" if status == "RECOVERABLE" else None),
                terms_reviewed_on=receipt["terms_reviewed_on"] if receipt else None,
                status=status, blockers=blockers, next_action=action,
                replacement=dict(eligible=not reasons, blockers=reasons, alternative_ids=alternatives,
                                 open_requests=reservations, overlap_ids=_overlap_ids(report)),
                research_authorized=False, download_authorized=False)


def _scope(requested):
    symbols = requested["symbols"]
    start, through = (date.fromisoformat(requested[k]) for k in ("start", "through"))
    if json_bytes(requested) != json_bytes(plan(symbols, start, through)):
        raise ValueError("Use the original plan for the exact symbols, settings and window")
    return symbols, start, through


def _check_replacement(home, requested, report, replacement, own_request=None):
    """Replay the original decision, then check for new conflicts out to the fresh cutoff."""
    through = replacement["audit_through"]
    if not requested["start"] <= through <= requested["through"]:
        return False
    if any(set(f["open_requests"]) - {own_request} for f in report["funds"].values()):
        return False
    if _overlap_ids(report) != replacement["overlap_ids"]:
        return False
    scope = report if requested["through"] == through else inventory(
        home, requested["symbols"], date.fromisoformat(requested["start"]), date.fromisoformat(through))
    current = _provenance(home, replacement["snapshot"], scope, own_request=own_request)
    return (digest(json_bytes(current)) == replacement["audit_sha256"]
            and current["replacement"]["eligible"] and requested["through"] >= current["capture_through"]
            and current["replacement"]["overlap_ids"] == replacement["overlap_ids"]
            and datetime.fromisoformat(requested["close_utc"]) <= now()
            < datetime.fromisoformat(requested["next_open_utc"]))


def reserve(home, requested, reason, *, replace_unreceipted=None):
    """Serialize planning with archive publication and concurrent sessions on the same home."""
    symbols, start, through = _scope(requested)
    replacement = None if replace_unreceipted is None else _bind_replacement(replace_unreceipted, requested)
    _directory(home / "history")
    with _writer(home, _REQUESTS) as folder:
        report = inventory(home, symbols, start, through)
        if not isinstance(reason, str) or not reason.strip():
            return None, report
        entry = dict(kind="request", symbols=symbols, start=requested["start"], through=requested["through"],
                     plan_sha256=digest(json_bytes(requested)), verification_reason=reason.strip(),
                     created_utc=now().isoformat())
        if replacement is None:
            if any(f["marilux"] != "NO_COMPARISON" for f in report["funds"].values()):
                return None, report
        else:
            if not _check_replacement(home, requested, report, replacement):
                return None, report
            entry["replacement"] = replacement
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
        replacement = entry.get("replacement")
        if replacement:
            overlaps = [] if _check_replacement(home, requested, report, replacement, key) else list(symbols)
        else:
            overlaps = [s for s, f in report["funds"].items()
                        if f["open_requests"] != [key] or any(r["provider"] == "Marilux"
                            and (r["raw"] or r["adjusted"]) for r in f["sources"])]
        result = dict(request=key, status="BLOCKED" if overlaps else "OPEN", overlaps=overlaps,
                      inventory=report, research_authorized=False, download_authorized=False)
        if replacement:
            result["replacement"] = replacement
        return result


def close_request(home, key):
    _directory(home / "history")
    with _writer(home, _REQUESTS) as folder:
        if key not in _open(folder.parent):
            raise ValueError("Expected an open verification request ID")
        entry = dict(kind="closed", request=key, closed_utc=now().isoformat())
        record(folder / digest(json_bytes(entry)), entry)
        return entry
