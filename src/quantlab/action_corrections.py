"""Immutable, evidence-backed action scenarios. Never rewrite a vendor panel."""

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _store, _writer, verify
from quantlab.history_sources import _read, _unique, member_hashes
from quantlab.history_validation import _series, validate_history
from quantlab.records import now

_COLLECTION = "action-corrections"
_FIELDS = {"cash": ("dividends", "amount"), "split": ("splits", "ratio")}


def _scope(receipt):
    return receipt["snapshot_sha256"], receipt["symbol"]


def in_scope(receipt, first, last, cutoff):
    """The opening balance is ex-action. Later splits affect adjusted share units."""
    for entry in receipt["entries"]:
        if entry["kind"] not in _FIELDS or entry["status"] not in ("OPEN", "CORRECTED", "CONFIRMED"):
            raise ValueError("Unexpected action decision")
        end = cutoff if entry["kind"] == "split" else last
        if first < entry["date"] <= end:
            yield entry


def tips(home):
    """Find the unique head per capture and ETF. Never choose a branch by mtime."""
    root = _directory(home / "history") / _COLLECTION
    if not root.exists() and not root.is_symlink():
        return {}
    nodes = {}
    for path in _directory(root).iterdir():
        # record() writes a temporary file before linking the final hash.
        if path.name.startswith("tmp") or path.name == ".DS_Store":
            continue
        nodes[path.name] = json.loads(_blob(root, path.name))
    parents = set()
    for node in nodes.values():
        parent = node["previous_sha256"]
        if parent is not None:
            if parent not in nodes or _scope(nodes[parent]) != _scope(node) or parent in parents:
                raise ValueError("Missing, mismatched or forked action correction history")
            parents.add(parent)
    heads = {}
    for key in nodes.keys() - parents:
        scope = _scope(nodes[key])
        if scope in heads:
            raise ValueError("Multiple correction histories for this snapshot and ETF")
        heads[scope] = key
    return heads


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 4096


def _evidence(doc, read, excluded, documents):
    if not isinstance(doc, dict) or doc.keys() != {"file", "sha256", "url", "locator", "type"}:
        raise ValueError("Expected evidence file, SHA-256, public URL, locator and type")
    name = doc["file"]
    if not _text(name) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or not _text(doc["locator"]):
        raise ValueError("Use a plain local evidence filename and a document locator")
    if not _text(doc["url"]):
        raise ValueError("Expected a public source URL")
    url = urlsplit(doc["url"])
    # State Street's published financial statements use a fixed viewer query.
    viewer = url.hostname == "connect.rightprospectus.com" and url.query == "site=FundsOld&SPV=true"
    if (url.scheme != "https" or not url.hostname or url.username is not None or (url.query and not viewer)
            or re.search(r"[\s\\]", doc["url"]) or (url.fragment and not re.fullmatch(r"page=[1-9][0-9]*", url.fragment))
            or doc["type"] not in ("issuer", "exchange", "filing", "review")):
        raise ValueError("Expected an HTTPS source and recognized evidence type")
    raw = documents[name] if name in documents else read(doc)
    if not raw or digest(raw) != doc["sha256"] or doc["sha256"] in excluded:
        raise ValueError("Missing, changed or reused provider evidence")
    documents[name] = raw


def _input(home, snapshot, symbol):
    manifest = verify(home, snapshot, current=True)
    objects = home / "history" / "objects"
    panels = json.loads(_blob(objects, manifest["normalized_sha256"]))
    if symbol not in panels or panels[symbol]["actions"] == "missing":
        raise ValueError("Expected a captured ETF with native action coverage")
    sources = [(name, sha) for source in manifest["sources"] for name, sha in source["files"].items()]
    excluded = {snapshot, manifest["normalized_sha256"], *(sha for _, sha in sources)}
    excluded.update(member_hashes((name, _blob(objects, sha)) for name, sha in sources
                                  if name.lower().endswith(".zip")))
    return manifest, panels[symbol], excluded


def _build(request, prior, inputs, read):
    if (not isinstance(request, dict) or request.keys() != {
            "schema", "snapshot_sha256", "symbol", "previous_sha256", "decided_at_utc", "changes"}
            or type(request["schema"]) is not int or request["schema"] != 1
            or not isinstance(request["changes"], list) or not request["changes"]):
        raise ValueError("Expected schema 1 and a nonempty action decision list")
    manifest, panel, excluded = inputs
    if prior and _scope(prior) != _scope(request):
        raise ValueError("Corrections must follow the same snapshot and ETF")
    decided = datetime.fromisoformat(request["decided_at_utc"])
    earliest = prior["decided_at_utc"] if prior else manifest["observed_at_utc"]
    if decided.utcoffset() != timedelta(0) or not datetime.fromisoformat(earliest) <= decided <= now():
        raise ValueError("Decision time must be UTC, after capture and prior decisions, and no later than now")
    original = {kind: {row["date"]: row[field] for row in panel[group]}
                for kind, (group, field) in _FIELDS.items()}
    entries = {(e["date"], e["kind"]): e for e in prior["entries"]} if prior else {}
    first, last = (date.fromisoformat(panel["bars"][i]["date"]) for i in (0, -1))
    calendar = xnys(first, last)
    documents, changed = {}, set()
    for row in request["changes"]:
        if not isinstance(row, dict) or row.keys() != {"date", "kind", "before", "after", "status", "reason", "sources"}:
            raise ValueError("Unexpected action decision fields")
        day, kind = row["date"], row["kind"]
        d = date.fromisoformat(day)
        if kind not in _FIELDS or day != d.isoformat() or not first <= d <= last or not calendar.is_session(d):
            raise ValueError("Use cash or split on an XNYS session in the observed window")
        if (day, kind) in changed or row["before"] != original[kind].get(day):
            raise ValueError("Duplicate decision or original terms differ from snapshot")
        changed.add((day, kind))
        before, after, status = row["before"], row["after"], row["status"]
        if after is not None:
            _, (value,) = next(_series([dict(date=day, value=after)], "value"))
            if kind == "split" and value == 1:
                raise ValueError("Use null to remove a split")
        equal = before == after or (before is not None and after is not None and Decimal(before) == Decimal(after))
        allowed = ("OPEN", "CONFIRMED") if equal else ("CORRECTED",)
        if status not in allowed:
            raise ValueError("Use CORRECTED only for a change to the original terms")
        if not _text(row["reason"]) or not isinstance(row["sources"], list) or not row["sources"]:
            raise ValueError("Every decision requires a rationale and evidence")
        for doc in row["sources"]:
            _evidence(doc, read, excluded, documents)
        if status != "OPEN" and all(doc["type"] == "review" for doc in row["sources"]):
            raise ValueError("A review alone cannot resolve an action")
        entries[day, kind] = row

    # Always reconstruct from original terms. Reopening a date removes the old overlay.
    actions = {}
    for kind, (group, field) in _FIELDS.items():
        effective = original[kind].copy()
        for (day, action), row in entries.items():
            if action == kind and row["status"] == "CORRECTED":
                if row["after"] is None:
                    del effective[day]
                else:
                    effective[day] = row["after"]
        actions[group] = [{"date": d, field: v} for d, v in sorted(effective.items())]
    validation = validate_history(panel["bars"], **actions)
    receipt = dict(request, purpose="action_scenario_only", research_authorized=False,
                   version=prior["version"] + 1 if prior else 1,
                   entries=[entries[k] for k in sorted(entries)], effective_actions=actions,
                   validation=validation, normalized_sha256=manifest["normalized_sha256"])
    return receipt, documents


def replay(home, key):
    """Rebuild every revision and its validation from the same verified original."""
    root = _directory(home / "history")
    chain = []
    while key is not None:
        receipt = json.loads(_blob(root / _COLLECTION, key))
        chain.append((key, receipt))
        key = receipt["previous_sha256"]
    if not chain:
        raise ValueError("Missing correction ID")
    inputs = _input(home, *_scope(chain[0][1]))
    prior = None
    for key, receipt in reversed(chain):
        request = {k: receipt[k] for k in ("schema", "snapshot_sha256", "symbol", "previous_sha256",
                                           "decided_at_utc", "changes")}
        rebuilt, _ = _build(request, prior, inputs, lambda doc: _blob(root / "objects", doc["sha256"]))
        if digest(json_bytes(rebuilt)) != key:
            raise ValueError("Correction differs from replay")
        prior = dict(rebuilt, correction_sha256=key)
    return prior


def review(home, path, *, record=False):
    request = json.loads(_read(path), object_pairs_hook=_unique)
    previous = request["previous_sha256"]
    prior = replay(home, previous) if previous is not None else None
    scope = _scope(request)
    receipt, documents = _build(request, prior, _input(home, *scope), lambda doc: _read(path.parent / doc["file"]))
    if not record:
        if tips(home).get(scope) not in (previous, digest(json_bytes(receipt))):
            raise ValueError("Stale predecessor. Follow the current correction ID")
        return receipt
    key = digest(json_bytes(receipt))
    with _writer(home, _COLLECTION) as captures:
        current = tips(home).get(scope)
        if current == key:
            return replay(home, key)
        if current != previous:
            raise ValueError("Stale predecessor. Follow the current correction ID")
        _store(captures, receipt, [documents])
    return dict(receipt, correction_sha256=key)


def arguments(commands):
    parser = commands.add_parser("action-corrections", help="Review evidence-backed action corrections offline")
    sub = parser.add_subparsers(dest="operation", required=True)
    for operation in ("scan", "record"):
        sub.add_parser(operation).add_argument("decision", type=Path)
    sub.add_parser("replay").add_argument("correction_id")
    audit = sub.add_parser("cash-audit", help="Recheck one fiscal year against archived State Street evidence")
    audit.add_argument("correction_id")
    audit.add_argument("--workbook-sha256", required=True)
    audit.add_argument("--fiscal-end", required=True, type=date.fromisoformat)
    audit.add_argument("--filed-total", required=True, help="Transcribed USD total to cents")
    sub.add_parser("list")


def run(args, home):
    if args.operation == "cash-audit":
        from quantlab.distribution_audit import audit
        result = audit(home, args.correction_id, args.workbook_sha256, args.fiscal_end, args.filed_total)
    elif args.operation == "list":
        result = [dict(snapshot_sha256=s, symbol=t, correction_sha256=k) for (s, t), k in sorted(tips(home).items())]
    elif args.operation == "replay":
        result = replay(home, args.correction_id)
    else:
        result = review(home, args.decision, record=args.operation == "record")
    print(json_bytes(result).decode(), end="")
