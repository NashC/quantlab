"""One-off restore and replay of an interrupted group during continuing acquisition.

Use the current encrypted backups in private scratch space. No writer lock,
live projection changes, provider calls or updates to maintenance status.
"""
import argparse
from contextlib import closing
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import audit_history
import audit_world
from audit_world import b
from quantlab import historian as h, historian_daily as daily, historian_window as window
from quantlab import world_database as world, world_monitor as monitor


def expected_tail(previous, current):
    group = previous["in_flight"]
    recovery = current["prior_recovery"]
    n = recovery["saved_prefix"]
    h.require(previous["vintage"] == current["vintage"] == monitor.VINTAGE
              and recovery["starts"] == previous["starts"]
              and isinstance(group, list) and 0 < len(group) <= daily.GROUP
              and len(set(group)) == len(group) and len(group) == recovery["charged_group_units"]
              and type(n) is int and 0 <= n < len(group)
              and previous["histories"] + previous["directories"] + len(group)
                  <= previous["requested"] <= daily.LIMIT
              and current["baseline"] == previous["baseline"] + previous["directories"] + previous["histories"] + n,
              "Inconsistent interrupted group or audit baseline")
    return group[n:]


def check_recovery(db, day, previous, current, collector):
    """Require the missing jobs first, followed by fully accounted groups."""
    tail = expected_tail(previous, current)
    saved = current["prior_recovery"]["saved_prefix"]
    calls = audit_history.reservations(collector)
    if saved:
        # The archive has advanced. Read the prior tail at the audited
        # baseline, never the last rows in the current database.
        start = current["baseline"] - saved
        rows = db.execute("SELECT job,reserved FROM responses WHERE rowid>? AND rowid<=? ORDER BY rowid",
                          (start, current["baseline"])).fetchall()
        group = previous["in_flight"]
        prior_day = previous["starts"][:10]
        h.require([name for name, _ in rows] == group[:saved]
                  and all(stamp[:10] == prior_day for _, stamp in rows), "Recovered prior prefix differs")
        matches = [stamp for stamp, batch, n in h.batches(db)
                   if stamp[:10] == prior_day and batch == group and n == saved]
        h.require(len(matches) == 1, "Prior partial reservation missing")
        audit_world.match_paid(calls, collector["subscriptions"], matches[0], group)
    jobs = [row[0] for row in db.execute("SELECT job FROM responses WHERE rowid>? ORDER BY rowid",
                                         (current["baseline"],))]
    h.require(jobs[:len(tail)] == tail and len(jobs) <= current["histories"] <= current["requested"] <= daily.LIMIT,
              "Restored archive does not cover the ordered recovery")
    ordered = []
    reserved = 0
    groups = sorted(row for row in h.batches(db) if row[0][:10] == str(day))
    for index, (stamp, group, completed) in enumerate(groups):
        h.require(len(group) <= daily.GROUP, "Oversized group")
        audit_world.match_paid(calls, collector["subscriptions"], stamp, group)
        reserved += len(group)
        if completed < len(group):
            # A paid transport failure can follow a successful restart.
            # Reconcile the entire charge but credit only the archived prefix.
            h.require(index == len(groups)-1 and current.get("state") == "provider_stop"
                      and current.get("reason_code") == "paid_transport"
                      and current.get("current") == group[completed]
                      and current.get("last_confirmed_job") == group[completed-1]
                      and current.get("group_reserved_units") == len(group)
                      and not current.get("in_flight") and len(jobs) == current["histories"]
                      and reserved + current.get("unreserved_units", 0) == current["requested"],
                      "Partial group lacks terminal evidence")
        ordered.extend(group[:completed])
    h.require(ordered == jobs and reserved <= current["requested"], "Restored ledger and archive disagree")
    return dict(recovered=len(tail), matched_units=reserved, saved=len(jobs),
                unsaved_reserved=reserved-len(jobs))


def same_snapshots(start, finish):
    # Rechecking the same verified snapshots can advance the timestamps.
    # A different snapshot requires fresh verification of that specific pair.
    return all(start[k]["snapshot"] == finish[k]["snapshot"] for k in ("collector", "research"))


def verify(day):
    daily.resume.ensure_ready(h.now())
    status = h._backup_status(h.HOME, h.now())
    collector, research = [window.read_json(b.BASE / f"{name}.json") for name in ("collector", "research")]
    h.require(collector["snapshot"] == status["collector"]["snapshot"]
              and research["snapshot"] == status["research"]["snapshot"]
              and collector["replay_checksum"] == b.replay_checksum(collector)
              and research["research_checksum"] == b.research_checksum(research), "Unverified backup pair")
    current = window.read_json(daily.resume.BASE / f"{day}.json")
    prior_day = day - timedelta(days=1)
    previous = window.read_json(daily.resume.BASE / f"{prior_day}.json")
    h.require(previous["starts"][:10] == str(prior_day) and current["starts"][:10] == str(day),
              "Unexpected checkpoint dates")
    expected_tail(previous, current)
    db = monitor.OUTPUT
    # Preserve space for the scheduled restore alongside this private one.
    world.room(b.BASE, 2 * h.capacity(h.HOME)["restore_bytes"] + db.stat().st_size + (3 << 30))
    with tempfile.TemporaryDirectory(dir=b.BASE, prefix="world-recovery-") as temp:
        root = Path(temp)
        copy = root / db.name
        wal = Path(str(db)+".wal")
        h.require(db.is_file() and not db.is_symlink() and not wal.exists(), "Projection unavailable")
        before = db.stat()
        shutil.copyfile(db, copy)
        copy.chmod(0o600)
        after = db.stat()
        h.require(not wal.exists() and before.st_ino == after.st_ino and before.st_size == after.st_size
                  and before.st_mtime_ns == after.st_mtime_ns, "Projection changed during copy")
        ledger = b.restored_evidence(collector["snapshot"], collector["digest"], root/"collector")
        h.require(all(ledger[k] == collector[k] for k in ("history", "quota", "subscriptions")),
                  "Restored collector differs")
        research_root = root / "research"
        research_root.mkdir(mode=0o700)
        entries = b.restore_research(research["snapshot"], research_root)
        h.require(b.fingerprint(entries) == research["digest"] and len(entries) == research["files"],
                  "Restored research inventory differs")
        path = research_root / monitor.SOURCE.relative_to("/")
        with closing(h.connection(path)) as restored:
            target = h.verify(restored)
            result = check_recovery(restored, day, previous, current, ledger)
        live = hashlib.sha256()
        with closing(h.connection(monitor.SOURCE)) as source:
            for row in world.entries(source, 0, target["responses"]):
                world.fingerprint(live, row)
        h.require(live.hexdigest() == target["sha256"], "Live prefix differs from restored archive")
        world.refresh(path, copy)
        replay = world.refresh(path, copy, verify=True)
        h.require(replay["verified"] and replay["caught_up"] and monitor.prefix(replay) == target
                  and replay["replayed_responses"] == target["responses"], "Incomplete replay")
        daily.resume.ensure_ready(h.now())
        h.require(same_snapshots(status, h._backup_status(h.HOME, h.now())),
                  "Backup snapshots changed during recovery")
        return dict(result, day=str(day), verified_responses=target["responses"],
                    replay=True, encrypted_restore=True, research_authorized=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.day)))
    except Exception as exc:
        # Do not expose private paths, job names or Restic output.
        raise SystemExit(f"Recovery unverified ({type(exc).__name__})") from None
