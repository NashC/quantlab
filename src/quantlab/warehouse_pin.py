"""Bind one complete EODHD reference per symbol to a fixed research window."""

import json
import subprocess
from datetime import date

from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, verify
from quantlab.history_compare import _window
from quantlab.history_coverage import panel_symbols
from quantlab.history_sources import _unique
from quantlab.lineage import ROOT


def reference_ids(selection, symbols):
    if set(selection) != set(symbols) or any(not isinstance(k, str) for k in selection.values()):
        raise ValueError("Expected one capture per requested ETF")
    return sorted(set(selection.values()))


def create(home, database, python, symbols, start, through, profile):
    selected = panel_symbols(symbols)
    data = subprocess.check_output([python, "-I", "-B", ROOT / "market/archive_screen.py",
                                    database, "--history", home / "history"])
    screen = json.loads(data, object_pairs_hook=_unique)
    if (screen["purpose"] != "historian_reference_screen" or screen["schema"] != 1
            or screen["audit"]["source_reconciliation"] != "PASS" or screen["research_authorized"] is not False):
        raise ValueError("Expected a reconciled historian screen")
    selection = {}
    for symbol in selected:
        fund = screen["funds"][symbol + ".US"]
        if any(r["raw_changes"] for r in fund["comparisons"]):
            raise ValueError(f"Resolve raw close revisions for {symbol} before pinning")
        selection[symbol] = fund["snapshot"]
    return bind(home, selection, selected, start, through, profile)


def bind(home, selection, symbols, start, through, profile, *, manifests=None):
    """Re-derive from the original immutable objects, independent of later database refreshes."""
    selected = panel_symbols(symbols)
    keys = reference_ids(selection, selected)
    if manifests is None:
        manifests = {k: verify(home, k, current=True) for k in keys}
    _, sessions = _window(selected, date.fromisoformat(start), date.fromisoformat(through),
                          min(manifests[k]["through"] for k in keys))
    if (sessions[0], sessions[-1]) != (start, through) or profile not in ("buy_and_hold", "periodic"):
        raise ValueError("Use canonical ISO session dates and a supported qualification profile")
    objects = home / "history" / "objects"
    funds, blockers = {}, []
    for key in keys:
        m = manifests[key]
        if m["provider"] != "EODHD" or m["schema"] != 2:
            raise ValueError("Only core EODHD reference deliveries can be pinned")
        source, = m["sources"]
        files = source["files"]
        panel = json.loads(_blob(objects, m["normalized_sha256"]))
        for s in selected:
            if selection[s] != key:
                continue
            if s not in source["symbols"]:
                raise ValueError(f"Selected delivery does not contain {s}")
            rows = [r for r in panel[s]["bars"] if start <= r["date"] <= through]
            if [r["date"] for r in rows] != sessions:
                blockers.append(f"{s} missing or unexpected reference sessions")
            info = m["funds"][s]["evidence"]
            if info["flagged_responses"] or info["receipt_review"]:
                blockers.append(f"{s} reference receipt requires review")
            funds[s] = dict(receipt=files["receipt.json"], normalized=m["normalized_sha256"],
                            rows=len(rows), bars_sha256=digest(json_bytes(rows)),
                            responses={k: files.get(f"{s}-{k}.json") for k in ("eod", "div", "splits")})
    pin = dict(schema=1, purpose="historian_reference_pin", research_authorized=False,
               selection=selection, funds=funds, profile=profile, start=start, through=through,
               sessions=len(sessions), sessions_sha256=digest(json_bytes(sessions)), blockers=blockers)
    return dict(pin=pin, pin_sha256=digest(json_bytes(pin)))


def resolve(home, record, references, symbols, start, through, profile, manifests):
    selection = record["pin"]["selection"]
    if sorted(references) != reference_ids(selection, symbols):
        raise ValueError("Reference set differs from the warehouse pin")
    expected = bind(home, selection, symbols, start, through, profile, manifests=manifests)
    if json_bytes(expected) != json_bytes(record):
        raise ValueError("Warehouse pin changed or belongs to a different scope")
    return selection
