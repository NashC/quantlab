"""Read-only price comparisons between two pinned historical ETF captures."""

import json
from datetime import date, datetime

from quantlab.calendar import xnys
from quantlab.codec import digest
from quantlab.data_verification import combined_status, verify_series
from quantlab.history import _blob, verify
from quantlab.history_coverage import STARTS, panel_symbols
from quantlab.history_sources import _members


def _price_sources(objects, manifest):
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


def _load(home, key):
    manifest = verify(home, key, current=True)
    objects = home / "history" / "objects"
    panels = json.loads(_blob(objects, manifest["normalized_sha256"]))
    basis = {symbol: group["volume_basis"] for group in manifest["sources"] for symbol in group["symbols"]}
    source = dict(snapshot=key, provider=manifest["provider"], through=manifest["through"],
                  capture_status=manifest["status"], issues=manifest["issues"], prices=_price_sources(objects, manifest),
                  observed_at_utc=manifest["observed_at_utc"], normalized_sha256=manifest["normalized_sha256"])
    return source, panels, basis


def compare_snapshots(home, candidate, reference, *, symbols, start, through, all_differences=False):
    """Replay both snapshots before comparing the requested prices, including absent funds."""
    if candidate == reference:
        raise ValueError("Supply two distinct snapshot IDs")
    selected = panel_symbols(symbols)
    if type(start) is not date or type(through) is not date or not max(STARTS[s] for s in selected) <= start < through:
        raise ValueError("Use two ordered closes within the selected funds' histories")
    left, new, new_basis = _load(home, candidate)
    right, old, old_basis = _load(home, reference)
    if through.isoformat() > min(left["through"], right["through"]):
        raise ValueError("Use a window within both capture cutoffs")
    calendar = xnys(start, through)
    if not calendar.is_session(start) or not calendar.is_session(through):
        raise ValueError("Use XNYS sessions for both endpoints")
    sessions = [s.date().isoformat() for s in calendar.sessions_in_range(start, through)]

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
        first, second = left["prices"].get(symbol), right["prices"].get(symbol)
        result["possible_reimport"] = False
        if first and second and first["files_sha256"] == second["files_sha256"]:
            times = {first["received_utc"], second["received_utc"]}
            if None in times or len(times) == 1:
                result["possible_reimport"] = True
                result["status"] = combined_status([result["status"], "UNVERIFIED"])
        funds[symbol] = result
    kind = "same_provider" if left["provider"] == right["provider"] else "cross_provider"
    return dict(schema=2, purpose="price_comparison_only", research_authorized=False,
                status=combined_status(f["status"] for f in funds.values()), comparison=kind,
                candidate=left, reference=right, calendar="XNYS", start=sessions[0], through=sessions[-1],
                expected_sessions=len(sessions), funds=funds)
