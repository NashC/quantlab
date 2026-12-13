"""Read-only price comparisons between two pinned historical ETF captures."""

import json
from datetime import date, datetime
from fractions import Fraction

from quantlab.calendar import xnys
from quantlab.codec import digest
from quantlab.data_verification import combined_status, verify_series
from quantlab.history import _blob, verify
from quantlab.history_coverage import ARCHIVE_STARTS, archive_symbols
from quantlab.history_sources import _members


def _price_sources(objects, manifest, include_splits=False):
    """Identify price inputs without mistaking a new import or action receipt for a fresh quote."""
    result = {}
    for group in manifest["sources"]:
        files = group["files"]
        if manifest["provider"] == "EODHD":
            receipt = json.loads(_blob(objects, files["receipt.json"]))
            for symbol in group["symbols"]:
                name = f"{symbol}-eod.json"
                received = datetime.fromisoformat(receipt["files"][name]["received"])
                result[symbol] = dict(files_sha256=[files[name]], received_utc=received.isoformat())
                if include_splits:
                    split = receipt["files"].get(f"{symbol}-splits.json")
                    result[symbol]["split_coverage"] = (
                        {k: split[k] for k in ("first", "through", "sha256")} if split else None)
        elif manifest["provider"] == "Marilux":
            # ZIP metadata and compression can change while the original CSVs remain identical.
            hashes = sorted(digest(data) for name, sha in files.items() if name.lower().endswith((".zip", ".csv"))
                            for _, data in _members(name, _blob(objects, sha)))
            when = group["retrieval_upper_bound_utc"] if group["retrieval_basis"] == "owner_reported" else None
            for symbol in group["symbols"]:
                result[symbol] = dict(files_sha256=hashes, received_utc=when)
        else:
            raise ValueError("Unsupported historical price source")
    return result


def _load(home, key, *, include_splits=False):
    manifest = verify(home, key, current=True)
    objects = home / "history" / "objects"
    panels = json.loads(_blob(objects, manifest["normalized_sha256"]))
    basis = {symbol: group["volume_basis"] for group in manifest["sources"] for symbol in group["symbols"]}
    source = dict(snapshot=key, provider=manifest["provider"], through=manifest["through"],
                  capture_status=manifest["status"], issues=manifest["issues"],
                  prices=_price_sources(objects, manifest, include_splits),
                  observed_at_utc=manifest["observed_at_utc"], normalized_sha256=manifest["normalized_sha256"])
    return source, panels, basis


def _possible_reimport(left, right, symbol):
    first, second = left["prices"].get(symbol), right["prices"].get(symbol)
    if not first or not second or first["files_sha256"] != second["files_sha256"]:
        return False
    times = {first["received_utc"], second["received_utc"]}
    return None in times or len(times) == 1


def _window(symbols, start, through, cutoff):
    selected = archive_symbols(symbols)
    if (type(start) is not date or type(through) is not date
            or not max(ARCHIVE_STARTS[s] for s in selected) <= start < through):
        raise ValueError("Use two ordered closes within the selected funds' histories")
    if through.isoformat() > cutoff:
        raise ValueError("Use a window within the capture cutoffs")
    calendar = xnys(start, through)
    if not calendar.is_session(start) or not calendar.is_session(through):
        raise ValueError("Use XNYS sessions for both endpoints")
    return selected, [s.date().isoformat() for s in calendar.sessions_in_range(start, through)]


def compare_snapshots(home, candidate, reference, *, symbols, start, through, all_differences=False):
    """Replay both snapshots before comparing the requested prices, including absent funds."""
    if candidate == reference:
        raise ValueError("Supply two distinct snapshot IDs")
    left, new, new_basis = _load(home, candidate)
    right, old, old_basis = _load(home, reference)
    selected, sessions = _window(symbols, start, through, min(left["through"], right["through"]))

    def window(panels, symbol):
        return [row for row in panels.get(symbol, {}).get("bars", [])
                if sessions[0] <= row["date"] <= sessions[-1]]

    funds = {}
    for symbol in selected:
        a, b = new_basis.get(symbol), old_basis.get(symbol)
        # Post-split share counts can change basis across retrievals, even for one vendor.
        volume = "exact" if a == b == "as_traded_shares" else "diagnostic"
        fields = dict(open="exact", high="exact", low="exact", close="exact",
                      adjusted_close="adjusted_return", volume=volume)
        result = verify_series(window(new, symbol), window(old, symbol), sessions=sessions, fields=fields,
                               all_differences=all_differences)
        result["volume_basis"] = dict(candidate=a, reference=b)
        result["possible_reimport"] = _possible_reimport(left, right, symbol)
        if result["possible_reimport"]:
            result["status"] = combined_status([result["status"], "UNVERIFIED"])
        funds[symbol] = result
    kind = "same_provider" if left["provider"] == right["provider"] else "cross_provider"
    return dict(schema=2, purpose="price_comparison_only", research_authorized=False,
                status=combined_status(f["status"] for f in funds.values()), comparison=kind,
                candidate=left, reference=right, calendar="XNYS", start=sessions[0], through=sessions[-1],
                expected_sessions=len(sessions), funds=funds)


def _volume_ledger(symbol, source, panel, sessions):
    """Check the rescaling provider's own ledger, including post-window events."""
    from quantlab.history_events import _KNOWN_SPLITS

    scope = source.get("prices", {}).get(symbol, {}).get("split_coverage")
    if not scope or scope["first"] > sessions[0] or scope["through"] < sessions[-1]:
        return None, []
    events = [r for r in panel["splits"] if r["date"] >= sessions[0]]
    ratios = {r["date"]: Fraction(r["ratio"]) for r in events}
    conflicts = []
    for day, ratio in _KNOWN_SPLITS.get(symbol, {}).items():
        if sessions[0] <= day <= scope["through"] and ratios.get(day) != ratio:
            conflicts.append(dict(date=day, known=str(ratio), reported=str(ratios[day]) if day in ratios else None))
    if events:
        calendar = xnys(date.fromisoformat(sessions[0]), date.fromisoformat(scope["through"]))
        for row in events:
            if not calendar.is_session(date.fromisoformat(row["date"])):
                conflicts.append(dict(row, reason="non_session"))
    return (None if conflicts else events), conflicts


def diagnose_snapshot(home, candidate, *, symbols, start, through, reference=None, inventory=None,
                      gld_workbook=None, gld_sha256=None, all_differences=False, schema=2):
    """Explain one immutable capture, optionally against a separate raw price source."""
    from quantlab.bar_diagnostics import diagnose_bars
    from quantlab.history_inventory import _replay
    from quantlab.history_sources import _read
    from quantlab.history_workbooks import gld_prices

    if sum(x is not None for x in (reference, inventory, gld_workbook)) > 1:
        raise ValueError("Choose one reference source per report")
    if gld_sha256 is not None and gld_workbook is None:
        raise ValueError("A GLD digest requires the sponsor workbook")
    if candidate == reference:
        raise ValueError("Supply two distinct snapshot IDs")
    left, panels, basis = _load(home, candidate, include_splits=schema == 2)
    selected, sessions = _window(symbols, start, through, left["through"])

    def window(rows):
        return [r for r in rows if sessions[0] <= r["date"] <= sessions[-1]]

    right, raw, units, other = None, {}, {}, {}
    if reference is not None:
        right, other, units = _load(home, reference, include_splits=schema == 2)
        for symbol in selected:
            bars = window(other.get(symbol, {}).get("bars", []))
            raw[symbol] = [{k: v for k, v in row.items() if k != "adjusted_close"} for row in bars]
    elif inventory is not None:
        _, manifest, _, prices = _replay(home, inventory, None)
        right = dict(inventory=inventory, provider=manifest["provider"], through=manifest["through"],
                     files=manifest["files"], purpose=manifest["purpose"])
        for (symbol, day), row in sorted(prices["raw"].items()):
            if symbol in selected and sessions[0] <= day <= sessions[-1]:
                raw.setdefault(symbol, []).append(dict(date=day, **row))
                units[symbol] = "as_traded_shares"
    elif gld_workbook is not None:
        if selected != ("GLD",):
            raise ValueError("Use the sponsor workbook for GLD alone")
        data = _read(gld_workbook)
        if gld_sha256 is not None and digest(data) != gld_sha256:
            raise ValueError("GLD workbook hash mismatch")
        raw["GLD"] = window(gld_prices(data))
        right = dict(provider="US GLD Historical Archive", workbook_sha256=digest(data))
    if right and right.get("through", sessions[-1]) < sessions[-1]:
        raise ValueError("Use a window within the reference cutoff")

    funds = {}
    for symbol in selected:
        panel = panels.get(symbol, {})
        actions = panel.get("actions", "missing")
        volume_splits, conflicts = None, []
        a, b = basis.get(symbol), units.get(symbol)
        if schema == 2 and {a, b} == {"provider_post_split_shares", "as_traded_shares"}:
            source, owner = (left, panel) if a == "provider_post_split_shares" else (right, other[symbol])
            volume_splits, conflicts = _volume_ledger(symbol, source, owner, sessions)
        fund = diagnose_bars(window(panel.get("bars", [])), sessions=sessions,
                             dividends=window(panel["dividends"]) if actions != "missing" else None,
                             splits=window(panel["splits"]) if actions != "missing" else None,
                             reference=raw.get(symbol, []) if right else None,
                             candidate_volume_basis=a, reference_volume_basis=b,
                             volume_splits=volume_splits, all_differences=all_differences, schema=schema)
        if conflicts:
            fund["volume"]["split_conflicts"] = conflicts
        if schema == 2 and reference is not None:
            fund["possible_reimport"] = _possible_reimport(left, right, symbol)
            if fund["possible_reimport"]:
                fund["limitations"].append("possible_reimport")
        funds[symbol] = dict(fund, actions=actions)
    return dict(schema=schema, purpose="bar_diagnostics_only", research_authorized=False,
                candidate=left, reference=right, calendar="XNYS", start=sessions[0], through=sessions[-1],
                funds=funds)
