"""Offline reconciliation of completed historical batches against both verified backups."""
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


def reservations(checkpoint):
    """Index the exact serialized reservation bytes, including the dated purpose tag."""
    calls = {}
    for name, sha in checkpoint["history"].items():
        if name.startswith("calls/"):
            day, index = name.removeprefix("calls/").rsplit("-", 1)
            b.require(sha not in calls, "duplicate reservation digest")
            calls[sha] = day, int(index)
    return calls


def match_attempt(calls, stamp, symbol, first, through):
    """Consume one slot. Unmatched ledger entries may belong to other jobs or failed attempts."""
    from history_request import INCEPTION

    day = date.fromisoformat(stamp[:10])
    row = {"reserved": stamp}
    candidates = [None]
    if through == "2026-12-11":
        if first == INCEPTION.get(symbol):
            candidates.append("historian_inception")
        if first == "2007-05-30" and symbol in {"EEM", "EFA", "GLD", "TLT", "VNQ"}:
            candidates.append("historian_backfill")
    for purpose in candidates:
        if purpose:
            row["purpose"] = purpose
        sha = b.sha(json.dumps(row, indent=2).encode())
        if sha in calls:
            recorded, index = calls.pop(sha)
            _, expected = collect.backfill_window(day, index)
            if (recorded == str(day) and expected == purpose and
                    (purpose or index + collect.PRIOR_USAGE.get(day, 0) < collect.DAILY_LIMIT)):
                return
    raise b.Failure("missing, reused or out-of-scope reservation")


def audit():
    from quantlab import eodhd_history as downloader

    status = downloader._backup_status(b.LAB, downloader.now())
    collector, research = [json.loads((b.BASE / f"{name}.json").read_bytes())
                           for name in ("collector", "research")]
    b.require(status["collector"]["snapshot"] == collector["snapshot"]
              and status["research"]["snapshot"] == research["snapshot"]
              and collector["replay_checksum"] == b.replay_checksum(collector)
              and research["research_checksum"] == b.research_checksum(research)
              and research.get("protection_version") == 2, "refresh backup verification")
    result = reconcile(b.LAB, collector, research)
    b.require(status == downloader._backup_status(b.LAB, downloader.now()), "backup changed during audit")
    return dict(result, backups=status)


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
            match_attempt(calls, meta["reserved"], name.split("-")[0], meta["first"], meta["through"])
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
        print(json.dumps(audit(), sort_keys=True, indent=2))
    except (b.Failure, OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Historical backup audit failed: {exc}")
