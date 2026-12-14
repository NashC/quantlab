"""Bind one complete EODHD reference per symbol to a fixed research window."""

import json
import subprocess
from datetime import date, datetime

from quantlab.archive_comparison import action_revisions, compare, preferred, vintage
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, verify
from quantlab.history_compare import _window
from quantlab.history_coverage import panel_symbols
from quantlab.history_sources import _json, _unique
from quantlab.lineage import ROOT


def reference_ids(selection, symbols):
    if set(selection) != set(symbols) or any(not isinstance(k, str) for k in selection.values()):
        raise ValueError("Expected one capture per requested ETF")
    return sorted(set(selection.values()))


def create(home, database, python, symbols, start, through, profile):
    return screen_and_pin(home, database, python, symbols, start, through, profile)[1]


def screen_and_pin(home, database, python, symbols, start, through, profile):
    """Keep the full warehouse screen and the selected reference pin on one database read."""
    selected = panel_symbols(symbols)
    data = subprocess.check_output([python, "-I", "-B", ROOT / "market/archive_screen.py",
                                    database, "--history", home / "history"])
    screen = json.loads(data, object_pairs_hook=_unique)
    if (screen["purpose"] != "historian_reference_screen" or screen["schema"] != 1
            or screen["audit"]["source_reconciliation"] != "PASS" or screen["research_authorized"] is not False):
        raise ValueError("Expected a reconciled historian screen")
    selection, comparisons = {}, {}
    for symbol in selected:
        fund = screen["funds"][symbol + ".US"]
        comparisons[symbol] = fund["comparisons"]
        _check_changes(symbol, comparisons[symbol])
        selection[symbol] = fund["snapshot"]
    inventory = sorted(set(selection.values()) | {r["other"] for rows in comparisons.values() for r in rows})
    result = bind(home, selection, selected, start, through, profile, inventory=inventory)
    if json_bytes(comparisons) != json_bytes(result["pin"]["comparisons"]):
        raise ValueError("Warehouse comparisons differ from the archived responses")
    return screen, result


def _check_changes(symbol, comparisons):
    if any(r["raw_changes"] for r in comparisons):
        raise ValueError(f"Resolve raw close revisions for {symbol} before pinning")
    if any(action_revisions(r) for r in comparisons):
        raise ValueError(f"Resolve dividend or split revisions for {symbol} before pinning")


def bind(home, selection, symbols, start, through, profile, *, manifests=None, inventory=None):
    """Re-derive from the original immutable objects, independent of later database refreshes."""
    selected = panel_symbols(symbols)
    keys = reference_ids(selection, selected)
    inventory = keys if inventory is None else inventory
    if not isinstance(inventory, list) or sorted(set(inventory)) != inventory or not set(keys) <= set(inventory):
        raise ValueError("Incomplete or unordered warehouse inventory")
    manifests = dict(manifests or {})
    for k in inventory:
        if k not in manifests:
            manifests[k] = verify(home, k, current=True)
    _, sessions = _window(selected, date.fromisoformat(start), date.fromisoformat(through),
                          min(manifests[k]["through"] for k in keys))
    if (sessions[0], sessions[-1]) != (start, through) or profile not in ("buy_and_hold", "periodic"):
        raise ValueError("Use canonical ISO session dates and a supported qualification profile")
    objects = home / "history" / "objects"

    def original(key):
        return _json(_blob(objects, key))

    funds, blockers = {}, []
    captures = {s: {} for s in selected}
    for key in inventory:
        m = manifests[key]
        if m["provider"] != "EODHD" or m["schema"] != 2:
            raise ValueError("Only core EODHD reference deliveries can be pinned")
        source, = m["sources"]
        files = source["files"]
        panel = original(m["normalized_sha256"])
        if not set(selected).intersection(panel):
            raise ValueError("Unrelated inventory capture")
        for s in selected:
            if s in panel:
                captures[s][key] = vintage(key, s, files, panel[s], original)
            if selection[s] != key:
                continue
            if s not in source["symbols"]:
                raise ValueError(f"Selected delivery does not contain {s}")
            rows = [r for r in panel[s]["bars"] if start <= r["date"] <= through]
            if [r["date"] for r in rows] != sessions:
                blockers.append(f"{s} missing or unexpected reference sessions")
            fund = m["funds"][s]
            info = fund["evidence"]
            if info["flagged_responses"] or info["receipt_review"]:
                blockers.append(f"{s} reference receipt requires review")
            elif any(start <= flag["date"] <= through for flag in fund["validation"]["flags"]):
                blockers.append(f"{s} reference validation flags in the selected window require review")
            for kind in ("dividends", "splits"):
                first, last, _ = captures[s][key][kind]
                if first > sessions[1] or last < through:
                    blockers.append(f"{s} incomplete reference {kind} coverage")
            funds[s] = dict(receipt=files["receipt.json"], normalized=m["normalized_sha256"],
                            rows=len(rows), bars_sha256=digest(json_bytes(rows)),
                            responses={k: files.get(f"{s}-{k}.json") for k in ("eod", "div", "splits")})
    comparisons = {}
    for s, choices in captures.items():
        key = selection[s]
        if preferred(choices.values()) != key:
            raise ValueError(f"Warehouse pin does not select the preferred capture for {s}")
        comparisons[s] = [compare(choices[key], item) for k, item in choices.items() if k != key]
        _check_changes(s, comparisons[s])
    pin = dict(schema=2, purpose="historian_reference_pin", research_authorized=False,
               inventory=inventory, comparisons=comparisons,
               latest_observed_utc=max(datetime.fromisoformat(manifests[k]["observed_at_utc"])
                                       for k in inventory).isoformat(),
               selection=selection, funds=funds, profile=profile, start=start, through=through,
               sessions=len(sessions), sessions_sha256=digest(json_bytes(sessions)), blockers=blockers)
    return dict(pin=pin, pin_sha256=digest(json_bytes(pin)))


def resolve(home, record, references, symbols, start, through, profile, manifests):
    selection = record["pin"]["selection"]
    if sorted(references) != reference_ids(selection, symbols):
        raise ValueError("Reference set differs from the warehouse pin")
    if record["pin"].get("schema") != 2 or not isinstance(record["pin"].get("inventory"), list):
        raise ValueError("Regenerate the warehouse pin with the screened delivery inventory")
    expected = bind(home, selection, symbols, start, through, profile,
                    manifests=manifests, inventory=record["pin"]["inventory"])
    if json_bytes(expected) != json_bytes(record):
        raise ValueError("Warehouse pin changed or belongs to a different scope")
    return selection
