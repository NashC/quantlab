"""Review dated corporate actions across deliveries without modifying qualification."""

import json
from collections import defaultdict
from datetime import date, datetime
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _publish, verify
from quantlab.history_coverage import STARTS
from quantlab.history_events import _KNOWN_SPLITS, _check, _issuer_documents, _read_evidence
from quantlab.history_inventory import _replay, _review
from quantlab.history_qualification import _price_flags
from quantlab.history_reconcile import _cash_screen, _return_bp
from quantlab.history_sources import _read, member_hashes, read_sources


def _documents(folder, source, expected):
    """Retain only the documents named in the validated independent record."""
    if source == "EODHD":
        files = read_sources(source, folder)
        name = "receipt.json"
        references = json.loads(files[name])["files"]
        for filename, entry in references.items():
            if digest(files[filename]) != entry["sha256"]:
                raise ValueError("EODHD evidence changed during review")
    else:
        name = "evidence.json"
        files = {name: _read(folder / name)}
        if digest(files[name]) != expected:
            raise ValueError("Issuer evidence changed during review")
        for document in _issuer_documents(json.loads(files[name])):
            filename = document["file"]
            if filename not in files:
                files[filename] = _read(folder / filename)
            if digest(files[filename]) != document["sha256"]:
                raise ValueError("Issuer document changed during review")
    if digest(files[name]) != expected:
        raise ValueError("Action evidence changed during review")
    return files


def _inputs(home, kind, key, symbol, folder, *, raw_closes=None):
    """Load one vintage. Never pair prices or attach cash across deliveries."""
    objects = home / "history" / "objects"
    if kind == "snapshot":
        manifest = verify(home, key, current=True)
        panels = json.loads(_blob(objects, manifest["normalized_sha256"]))
        if symbol not in panels:
            raise ValueError("ETF absent from snapshot")
        panel = panels[symbol]
        sources = _read_evidence(folder, manifest)
        members = member_hashes((name, _blob(objects, sha)) for group in manifest["sources"]
                                for name, sha in group["files"].items() if name.lower().endswith(".zip"))
        if any(members.intersection((ledger.sha256, *ledger.documents))
               for fund in sources[2].values() for ledger in fund.values()):
            raise ValueError("Independent evidence reuses a provider ZIP member")
        details = manifest["funds"][symbol]
        flags = details["validation"].get("flags", [])
        warnings = list(manifest["issues"])
        if any(details["evidence"].get(k) for k in ("gaps", "flagged_responses", "receipt_review")):
            warnings.append("Source receipt or cash schedule requires review")
    elif kind == "inventory":
        files, manifest, amounts, prices = _replay(home, key, None)
        sources = _read_evidence(folder, manifest)
        staged = _review(key, files, manifest, amounts, None, sources)["funds"][symbol]
        if not any(staged[mode] for mode in ("raw", "adj", "dividends")):
            raise ValueError("ETF absent from delivery")
        raw, adjusted = prices["raw"], prices["adj"]
        # A raw-only delivery can support cash sensitivities. Keep it out of
        # the paired bars used for provider adjustment checks.
        if raw_closes is not None:
            rejected = set((staged["raw"] or {}).get("invalid_bars", []))
            raw_closes.update({day: row["close"] for (ticker, day), row in raw.items()
                               if ticker == symbol and day not in rejected})
        invalid = {d for mode in ("raw", "adj") for d in (staged[mode] or {}).get("invalid_bars", [])}
        bars = [dict(date=day, **raw[ticker, day], adjusted_close=adjusted[ticker, day]["close"])
                for ticker, day in sorted(raw.keys() & adjusted.keys()) if ticker == symbol and day not in invalid]
        dividends = [dict(date=d, amount=v) for d, v in sorted(amounts.get(symbol, {}).items())]
        panel = dict(bars=bars, dividends=dividends, splits=[], actions="missing")
        flags = (staged["dividends"] or {}).get("flags", []) + _price_flags(symbol, bars, adjusted, None)
        warnings = []
        if any(staged[mode] and staged[mode]["unexpected_rows"] for mode in ("raw", "adj")):
            warnings.append("Unexpected trading dates")
    else:
        raise ValueError("Expected one snapshot or inventory")
    if raw_closes is not None and kind == "snapshot":
        raw_closes.update({row["date"]: row["close"] for row in panel["bars"]})
    return manifest, panel, sources, flags, warnings


def _returns(before, after, cash, split):
    """Compute exact growth factors for one old share and cash per new share."""
    prior, close = Fraction(before["close"]), Fraction(after["close"])
    adjusted = Fraction(after["adjusted_close"]) / Fraction(before["adjusted_close"])
    amount, ratio = Fraction(cash), Fraction(split)
    basis = prior - ratio * amount
    growth = dict(price_only=close / prior, split_only=ratio * close / prior,
                  economic=ratio * (close + amount) / prior,
                  backward=ratio * close / basis if basis > 0 else None)
    return dict(raw_closes=[before["close"], after["close"]],
                adjusted_closes=[before["adjusted_close"], after["adjusted_close"]],
                adjusted_bp=_return_bp(adjusted),
                **{f"{name}_bp": _return_bp(value) for name, value in growth.items()},
                within_one_bp=[name for name, value in growth.items()
                               if value is not None and abs(adjusted - value) * 10000 <= 1])


def _status(row, old, checks, provisional):
    if row["flags"]:
        if not old or old["status"] == "MATCHED":
            return "OPEN"
        return "REOPENED" if old["status"] == "RESOLVED" else "CONTINUING"
    if row["uncovered"] or not row["returns"] or provisional:
        return "UNVERIFIED"
    if old and old["status"] != "MATCHED":
        return "RESOLVED" if checks["status"] == "PASS" else "UNVERIFIED"
    return "MATCHED"


def _observations(symbol, panel, sessions, ledgers, checks, flags, previous, warnings):
    by_day = {row["date"]: row for row in panel["bars"]}
    reported_cash = {row["date"]: row["amount"] for row in panel["dividends"]}
    reported_splits = {row["date"]: row["ratio"] for row in panel["splits"]}
    independent = {kind: ledger.rows for kind, ledger in ledgers.items()}
    cash, splits = independent.get("dividends", {}), independent.get("splits", {})
    days = cash.keys() | splits.keys() | reported_cash.keys() | reported_splits.keys()
    reasons = defaultdict(list)
    for origin, findings in (("primary", flags), ("independent", checks["flags"])):
        for flag in findings:
            reasons[flag["date"]].append(dict(flag, origin=origin))
    known_splits = _KNOWN_SPLITS.get(symbol, {})
    days.update(known_splits)
    conditional = _cash_screen(panel["bars"], sessions, ledgers) if by_day else None
    if conditional:
        for flag in conditional["flags"]:
            if flag["date"] not in known_splits and flag["date"] not in reported_splits:
                reasons[flag["date"]].append(dict(flag, origin="conditional", assumption="no_simultaneous_split"))
    days.update(reasons)
    # Preserve a previously reported action even if both feeds drop it. A
    # price-only return can fit the revised prices and still hide a lost event.
    for day, old in previous.items():
        for kind, primary, secondary in (("cash", reported_cash, cash), ("split", reported_splits, splits)):
            reason = f"disappeared_{kind}"
            seen = (old[f"reported_{kind}"] is not None or old[f"independent_{kind}"] is not None
                    or any(flag["reason"] == reason for flag in old["flags"]))
            if seen and day not in primary and day not in secondary:
                reasons[day].append(dict(date=day, origin="previous", reason=reason))
    days.update(previous)
    observations = {}
    for prior, day in pairwise(sessions):
        if day not in days:
            continue
        row = dict(previous_session=prior, reported_cash=reported_cash.get(day),
                   reported_split=reported_splits.get(day), independent_cash=cash.get(day),
                   independent_split=splits.get(day), flags=reasons[day], returns=None)
        unknown = [kind for kind in ("dividends", "splits")
                   if kind not in ledgers or not ledgers[kind].first <= day <= ledgers[kind].through]
        row["uncovered"] = unknown
        if prior in by_day and day in by_day and "dividends" not in unknown:
            # Partial cash evidence can still reveal omitted adjustments.
            # Never presume an unknown split is absent over a reported split.
            if "splits" not in unknown or (day in cash and day not in reported_splits and day not in known_splits):
                row["returns"] = _returns(by_day[prior], by_day[day], cash.get(day, "0"), splits.get(day, "1"))
                if "splits" in unknown:
                    row["returns"]["assumption"] = "no_simultaneous_split"
        provisional = warnings or any(ledger.provisional(day, day) for ledger in ledgers.values())
        row["status"] = _status(row, previous.get(day), checks, provisional)
        observations[day] = row
    return observations


def _build(home, kind, key, symbol, folder, previous):
    manifest, panel, sources, flags, warnings = _inputs(home, kind, key, symbol, folder)
    source, fingerprint, funds = sources
    if symbol not in funds:
        raise ValueError("Supply independent action evidence for the selected ETF")
    documents = _documents(folder, source, fingerprint)
    start, end = max(STARTS.values()), date.fromisoformat(manifest["through"])
    if end <= start:
        raise ValueError("Action review needs at least two sessions")
    sessions = [s.date().isoformat() for s in xnys(start, end).sessions_in_range(start, end)]
    feeds = dict(prices=manifest["provider"], actions=panel["actions"],
                 dividend_file=kind == "inventory" and bool(panel["dividends"]))
    observed = datetime.fromisoformat(manifest["observed_at_utc"])
    if previous and (previous["symbol"] != symbol or previous["feeds"] != feeds
                     or previous["evidence_source"] != source
                     or previous["input_kind"] != kind or previous["through"] > manifest["through"]
                     or datetime.fromisoformat(previous["observed_at_utc"]) > observed):
        raise ValueError("Follow up the same ETF and feeds with equal or later coverage and capture time")
    checks = _check(symbol, panel, funds[symbol], sessions, manifest["provider"])
    observations = _observations(symbol, panel, sessions, funds[symbol], checks, flags,
                                 previous["observations"] if previous else {}, warnings)
    open_dates = [day for day, row in observations.items() if row["status"] not in ("MATCHED", "RESOLVED")]
    receipt = dict(schema=1, purpose="action_review_only", research_authorized=False,
                   status="FOLLOW_UP" if open_dates or warnings or checks["status"] != "PASS" else "RECONCILED",
                   symbol=symbol, input_kind=kind, input_sha256=key, feeds=feeds,
                   observed_at_utc=manifest["observed_at_utc"], start=sessions[0], through=sessions[-1],
                   previous_sha256=previous["review_sha256"] if previous else None,
                   evidence_source=source, evidence_sha256=fingerprint,
                   documents={name: digest(raw) for name, raw in documents.items()},
                   independent_events=checks, source_warnings=warnings, open_dates=open_dates,
                   observations=observations)
    return receipt, documents


def _replay_chain(home, key):
    """Verify each ancestor and rebuild in order from archived original files."""
    root = _directory(home / "history")
    chain = []
    while key is not None:
        receipt = json.loads(_blob(root / "action-reviews", key))
        chain.append((key, receipt))
        key = receipt["previous_sha256"]
    prior = None
    for key, receipt in reversed(chain):
        with TemporaryDirectory() as folder:
            for name, sha in receipt["documents"].items():
                if not name or name in (".", "..") or Path(name).name != name:
                    raise ValueError("Invalid evidence filename")
                with (Path(folder) / name).open("xb") as stream:
                    stream.write(_blob(root / "objects", sha))
            rebuilt, _ = _build(home, receipt["input_kind"], receipt["input_sha256"],
                                receipt["symbol"], Path(folder), prior)
        if digest(json_bytes(rebuilt)) != key:
            raise ValueError("Action review differs from its original receipt")
        prior = dict(review_sha256=key, **rebuilt)
        yield prior


def replay(home, key):
    """Return only the tip after verifying its complete history."""
    latest = None
    for receipt in _replay_chain(home, key):
        latest = receipt
    return latest


def review(home, *, kind, key, symbol, evidence, previous=None, record=False):
    prior = replay(home, previous) if previous is not None else None
    receipt, documents = _build(home, kind, key, symbol, evidence, prior)
    if not record:
        return receipt
    review_id = digest(json_bytes(receipt))
    try:
        _publish(home, "action-reviews", receipt, [documents])
    except FileExistsError:
        return replay(home, review_id)
    return dict(review_sha256=review_id, **receipt)


def arguments(commands):
    parser = commands.add_parser("action-review", help="Reconstruct corporate actions and follow dated discrepancies")
    sub = parser.add_subparsers(dest="operation", required=True)
    for command in ("scan", "record"):
        check = sub.add_parser(command)
        origin = check.add_mutually_exclusive_group(required=True)
        origin.add_argument("--snapshot")
        origin.add_argument("--inventory")
        check.add_argument("--symbol", required=True, choices=sorted(STARTS))
        check.add_argument("--events", required=True, type=Path)
        check.add_argument("--previous", help="Full review ID to compare with this capture")
    sub.add_parser("replay").add_argument("review_id")


def run(args, home):
    if args.operation == "replay":
        result = replay(home, args.review_id)
    else:
        result = review(home, kind="snapshot" if args.snapshot is not None else "inventory",
                        key=args.snapshot if args.snapshot is not None else args.inventory, symbol=args.symbol,
                        evidence=args.events, previous=args.previous, record=args.operation == "record")
    print(json_bytes(result).decode(), end="")
