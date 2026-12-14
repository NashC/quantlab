"""Match each worldwide response to a distinct paid reservation and a restored Mac snapshot."""
import fcntl
import json
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit_history as audit
from audit_history import b, collect


def match_paid(calls, subscriptions, stamp, group=None):
    day = stamp[:10]
    batch = None if group is None else dict(units=len(group), jobs_sha256=b.sha(json.dumps(group).encode()))
    for policy in subscriptions.get(day, ()):
        raw = collect.reservation_bytes(stamp, policy, batch)
        slot = calls.get(b.sha(raw))
        if slot and slot[0] == day:
            collect.validate_reservation(json.loads(raw), date.fromisoformat(day), slot[1])
            del calls[b.sha(raw)]
            return
    raise b.Failure("missing or reused paid reservation")


def reconcile(*, prior=None):
    from quantlab import historian as world

    status = world._backup_status(b.LAB, world.now())
    collector, research = [json.loads((b.BASE / f"{name}.json").read_bytes())
                           for name in ("collector", "research")]
    b.require(status["collector"]["snapshot"] == collector["snapshot"]
              and status["research"]["snapshot"] == research["snapshot"]
              and collector["replay_checksum"] == b.replay_checksum(collector)
              and research["research_checksum"] == b.research_checksum(research),
              "refresh backup verification")
    calls = audit.reservations(collector)
    # Consume the original ETF reservations first so none can be reused in the new archive.
    for path in (b.LAB / "providers/eodhd/historical").glob("*/delivery/receipt.json"):
        for name, meta in json.loads(path.read_bytes())["files"].items():
            stamp = meta["reserved"]
            audit.match_attempt(calls, stamp, name.split("-")[0], meta["first"], meta["through"],
                                collector.get("subscriptions", {}).get(stamp[:10], ()))
    before = len(calls)
    units = 0
    reviewed = {}
    with (world.ROOT/".lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        entries = b.manifest(b.HOME, b.ROOTS)
        b.require(research["digest"] == b.fingerprint(entries), "research differs from restored snapshot")
        for path in sorted(world.ROOT.glob("*.sqlite")):
            b.require(str(path.relative_to(b.HOME)) in entries, "unbacked archive")
            with closing(world.connection(path)) as db:
                prefix = world.verify(db, prior=(prior or {}).get(path.stem))
                members = set()
                for slot, group, n in world.batches(db):
                    match_paid(calls, collector["subscriptions"], slot, group)
                    members.update(group[:n])
                    units += len(group)
                for job,stamp in db.execute("SELECT job,reserved FROM responses"):
                    if job not in members:
                        match_paid(calls, collector["subscriptions"], stamp)
                        units += 1
                reviewed[path.stem] = dict(world.summary(db), verified_prefix=prefix)
        b.require(set(prior or {}) <= reviewed.keys(), "missing previously verified archive")
        b.require(reviewed and before > len(calls), "no worldwide responses")
        b.require(status == world._backup_status(b.LAB, world.now()), "backup changed during audit")
    return dict(backup_integrity="PASS", worldwide_reservations_matched=before-len(calls),
                reserved_units_matched=units, archives=reviewed)


if __name__ == "__main__":
    print(json.dumps(reconcile(), indent=2))
