"""Offline reconciliation of completed historical batches against both verified backups."""
import hashlib
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE.parent)]

import backup as b
import collect


def reservations(checkpoint, *, slot_order=collect.call_order):
    """Index the exact serialized reservation bytes, including the dated purpose tag."""
    calls = {}
    slots = defaultdict(int)
    names = [name for name in checkpoint["history"] if name.startswith("calls/")]
    prefix = hashlib.sha256()
    marker = checkpoint.get("quota")
    if marker is not None:
        b.require(type(marker["count"]) is int and 0 < marker["count"] <= len(names),
                  "incomplete quota checkpoint")
    try:
        for name in sorted(names, key=lambda name: slot_order(Path(name))):
            day, index = slot_order(Path(name))
            b.require(name == f"calls/{date.fromisoformat(day)}-{slots[day]:02}", "quota slot gap")
            slots[day] += 1
            sha = checkpoint["history"][name]
            b.require(sha not in calls and len(sha) == 64, "duplicate or invalid reservation digest")
            calls[sha] = day, index
            # Like the Pi, tolerate a charged tail after an interrupted checkpoint.
            prefix.update(bytes.fromhex(sha))
            if marker is not None and len(calls) == marker["count"]:
                b.require(marker["digest"] == prefix.hexdigest(), "quota checkpoint mismatch")
    except collect.Reject as exc:
        raise b.Failure("invalid quota filename") from exc
    return calls


def match_attempt(calls, stamp, symbol, first, through, policies=()):
    """Consume one slot. Unmatched ledger entries may belong to other jobs or failed attempts."""
    from history_request import ARCHIVE_ONLY, INCEPTION

    day = date.fromisoformat(stamp[:10])
    candidates = [] if symbol in ARCHIVE_ONLY else [json.dumps(dict(reserved=stamp), indent=2).encode()]
    if through == "2026-12-11":
        if first == INCEPTION.get(symbol):
            candidates.append(json.dumps(dict(reserved=stamp, purpose="historian_inception"), indent=2).encode())
        if first == "2007-05-30" and symbol in {"EEM", "EFA", "GLD", "TLT", "VNQ"}:
            candidates.append(json.dumps(dict(reserved=stamp, purpose="historian_backfill"), indent=2).encode())
    # Reconstruct only from policies witnessed in the restored ledger on this UTC
    # date. Current Pi configuration cannot legitimize a past reservation.
    candidates.extend(collect.reservation_bytes(stamp, policy) for policy in policies)
    for raw in candidates:
        sha = b.sha(raw)
        if sha not in calls:
            continue
        recorded, index = calls[sha]
        try:
            collect.validate_reservation(json.loads(raw), day, index)
        except collect.Reject:
            break
        if recorded == str(day):
            del calls[sha]
            return
    raise b.Failure("missing, reused or out-of-scope reservation")


def audit(*, preflight=False):
    from quantlab import eodhd_history as downloader

    status = downloader._backup_status(b.LAB, downloader.now())
    collector, research = [json.loads((b.BASE / f"{name}.json").read_bytes())
                           for name in ("collector", "research")]
    b.require(status["collector"]["snapshot"] == collector["snapshot"]
              and status["research"]["snapshot"] == research["snapshot"]
              and collector["replay_checksum"] == b.replay_checksum(collector)
              and research["research_checksum"] == b.research_checksum(research)
              and research.get("protection_version") in (2, 3), "refresh backup verification")
    if preflight:
        b.require(collector.get("quota") and reservations(collector), "missing quota checkpoint")
        verify_pins(b.LAB, research)
        result = dict(preflight="PASS")
    else:
        result = reconcile(b.LAB, collector, research)
    b.require(status == downloader._backup_status(b.LAB, downloader.now()), "backup changed during audit")
    return dict(result, backups=status)


def verify_pins(lab, research):
    """A partial run may add files, but must not lose a single backed-up input."""
    prefixes = tuple(f"{lab.name}/{part}/" for part in (
        "providers/eodhd/historical", "history/snapshots", "history/objects"))
    pins = {k: v for k, v in research["authority"].items() if k.startswith(prefixes)}
    b.require(pins, "missing historical backup index")
    for name, sha in pins.items():
        path = lab.parent / name
        b.require(".." not in path.parts and path.resolve() == path and path.is_file()
                  and b.sha(path.read_bytes()) == sha, "historical file differs from verified backup")


def reconcile(lab, collector, research):
    """Replay a live or isolated restored archive using only trusted checkout code."""
    from quantlab import eodhd_history as downloader, history

    calls = reservations(collector)
    initial = len(calls)
    raw = lab / "providers/eodhd/historical"
    snapshots = lab / "history/snapshots"
    objects = lab / "history/objects"
    roots = [raw, snapshots, objects]
    prefixes = tuple(str(root.relative_to(lab.parent)) + "/" for root in roots)
    saved = {k: v for k, v in research["authority"].items() if k.startswith(prefixes)}
    b.require(saved == b.protected_files(b.manifest(lab.parent, roots)), "history differs from research backup")
    captures = defaultdict(list)
    for path in snapshots.iterdir():
        if path.name == ".DS_Store":
            continue
        manifest = json.loads(history._blob(snapshots, path.name))
        if manifest["provider"] == "EODHD":
            captures[manifest["sources"][0]["files"]["receipt.json"]].append(path.name)

    batches = {}
    for folder in sorted(raw.iterdir()):
        if folder.name == ".DS_Store":
            continue
        replay = downloader.process(lab, folder.name)
        b.require(replay["remaining_endpoints"] == 0, f"incomplete batch {folder.name}")
        receipt = json.loads((folder / "delivery/receipt.json").read_bytes())
        for name, meta in receipt["files"].items():
            policies = collector.get("subscriptions", {}).get(meta["reserved"][:10], ())
            match_attempt(calls, meta["reserved"], name.split("-")[0], meta["first"], meta["through"], policies)
        ids = captures[replay["receipt_sha256"]]
        b.require(ids, f"missing imported snapshot for {folder.name}")
        for key in ids:
            manifest = history.verify(lab, key, current=True)
            b.require(manifest["normalized_sha256"] == replay["normalized_sha256"]
                      and manifest["through"] == replay["plan"]["through"], "snapshot differs from delivery")
        batches[folder.name] = dict(status=replay["status"], snapshots=sorted(ids),
                                    responses=replay["completed_calls"], warnings=replay["warnings"])
    b.require(batches, "no historical batches")
    b.require(saved == b.protected_files(b.manifest(lab.parent, roots)), "history changed during audit")
    return dict(backup_integrity="PASS", research_authorized=False, batches=batches,
                reservations_matched=initial - len(calls), other_reservations=len(calls))


if __name__ == "__main__":
    try:
        b.require(sys.argv[1:] in ([], ["--preflight"]), "unknown audit option")
        print(json.dumps(audit(preflight=bool(sys.argv[1:])), sort_keys=True, indent=2))
    except (b.Failure, OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Historical backup audit failed: {exc}")
