"""Offline pilot recovery evidence. Never installs a journal or clears a fence.

Seal a consistent copy of ownership and quota state separately from the
immutable CMS receipts. Verify only in a private scratch workspace, using
an externally retained checkpoint hash and independently recovered receipts.
"""
import base64
from contextlib import closing
from datetime import datetime, timedelta
import fcntl
import json
from itertools import groupby
import shutil
from pathlib import Path
import sqlite3
import tempfile

import pi_scheduler as scheduler
from pi_scheduler import worker, pi_stage as stage, digest, identity
from pi_stage import require

MAX_STATE = 32 << 20


def _encode(data):
    return base64.b64encode(data).decode("ascii")


def _read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 65536,
            "Invalid quota file")
    return _encode(path.read_bytes())


def capture(root, spool):
    """Return sensitive bytes for immediate encryption, never a public report."""
    stage.private(root, directory=True)
    with (root / ".pi-scheduler.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with worker.c.account(root) as quota:
            pin = worker._approved()
            path = root / worker.OWNER
            require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_STATE,
                    "Invalid owner journal")
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as source, \
                    closing(sqlite3.connect(":memory:")) as copy:
                source.backup(copy)
                require(copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Journal integrity")
                journal = copy.serialize()
            calls = {p.name: _read(p) for p in quota.calls.iterdir()}
            require(len(calls) == len(quota.times) and calls, "Missing quota evidence")
            record = dict(version=1, pin=pin, journal=_encode(journal), calls=calls,
                          marker=_read(quota.checkpoint), receipts=stage.listing(spool))
            data = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
            require(len(data) <= MAX_STATE, "Checkpoint too large")
            return data


def _check_frame(data, jobs, slot, complete):
    """Bind each decrypted receipt to the ordered reservation, even on a partial stop."""
    header, separator, body = data.partition(b"\n")
    require(separator and len(header) <= 2048 and body, "Invalid group envelope")
    info = json.loads(header, object_pairs_hook=worker.c._unique_keys)
    previous = datetime.fromisoformat(slot)
    offset = 0
    for job in jobs:
        if offset == len(body):
            require(not complete and info["status"] in ("http", "stop"), "Unexpected partial group")
            return
        end = body.find(b"\n", offset, offset+1024)
        require(end > offset, "Missing receipt header")
        meta = json.loads(body[offset:end], object_pairs_hook=worker.c._unique_keys)
        size = meta["length"]
        require(type(size) is int and 0 < size <= worker.LIMIT and end+1+size <= len(body),
                "Invalid receipt size")
        offset = end+1+size
        start, finish = (datetime.fromisoformat(meta[k]) for k in ("reserved", "received"))
        require(meta["status"] == "ok" and meta["slot"] == slot and meta["job"] == job
                and meta["sha256"] == digest(body[end+1:offset])
                and start.utcoffset() == finish.utcoffset() == timedelta()
                and previous.date() == start.date() == finish.date() and previous <= start <= finish,
                "Receipt differs from reservation or payload")
        previous = finish
    require(complete and offset == len(body) and info == dict(status="group", count=len(jobs)),
            "Group completion differs")


def _inspect(folder, record, spool, key):
    pin = record["pin"]
    calls = folder / "calls"
    calls.mkdir(mode=0o700)
    for name, encoded in record["calls"].items():
        require(Path(name).name == name and name not in (".", ".."), "Invalid slot name")
        worker.c.call_order(Path(name))
        (calls / name).write_bytes(base64.b64decode(encoded, validate=True))
    (folder / ".quota.json").write_bytes(base64.b64decode(record["marker"], validate=True))
    quota = worker.c.Quota(folder, None)
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(base64.b64decode(record["journal"], validate=True))
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Journal integrity")
        (raw, evidence, cursor), = db.execute("SELECT * FROM handoff").fetchall()
        plan = json.loads(raw)
        worker._validate(plan, pin)
        require(json.loads(evidence) == pin and scheduler.validate(plan) == pin["epoch"],
                "Restored queue differs")
        intents = db.execute("SELECT position,jobs,complete,snapshot,digest FROM intents ORDER BY position").fetchall()
        attempts = db.execute("SELECT position,units FROM attempts ORDER BY rowid").fetchall()
    entries = (worker.c.read(path) for path in sorted(calls.glob(pin["day"]+"-*"), key=worker.c.call_order))
    batches = [entry for entry in entries if "batch" in entry]
    receipts = dict(record["receipts"])
    position = requested = 0
    pending = False
    for index, (start, raw_jobs, complete, snapshot, sha) in enumerate(intents):
        jobs = json.loads(raw_jobs)
        n = len(jobs)
        require(not pending and start == position and 2 <= n <= 300
                and plan["jobs"][start:start+n] == jobs, "Delivery order mismatch")
        batch = identity(dict(epoch=pin["epoch"], offset=start, jobs=jobs))
        matches = [name for name in receipts if name.startswith(batch + ".")]
        pending = snapshot is None
        reserved = index < len(batches)
        if reserved:
            require(batches[index]["batch"] == dict(units=n, jobs_sha256=digest(raw_jobs.encode())),
                    "Reservation differs from journal")
        require(complete in (0, 1) and (reserved or not complete), "Completion without reservation")
        if pending:
            require(sha is None and len(matches) <= 1 and (reserved or not matches),
                    "Uncertain delivery evidence differs")
        else:
            require(reserved and complete == 1 and worker._sha(snapshot) and len(matches) == 1
                    and receipts[matches[0]] == sha, "Missing acknowledged receipt")
            position += n
        if matches:
            frame = stage.read(spool / matches[0], key)
            _check_frame(frame, jobs, batches[index]["reserved"], complete)
            receipts.pop(matches[0])
    require(not receipts and position == cursor and len(batches) <= len(intents),
            "Unmatched receipts, cursor or reservations")
    # Failed free lookups may repeat the same offset. They still consume
    # local requested units. Never infer authorization from a pending intent.
    groups = [(start, [units for _, units in rows])
              for start, rows in groupby(attempts, key=lambda row: row[0])]
    require(len(intents) <= len(groups) <= len(intents) + int(not pending), "Missing attempt history")
    for index, (start, sizes) in enumerate(groups):
        expected = intents[index][0] if index < len(intents) else cursor
        require(start == expected and all(type(n) is int and 2 <= n <= 300
                and start+n <= len(plan["jobs"]) for n in sizes), "Invalid attempted group")
        if index < len(intents):
            require(sizes[-1] == len(json.loads(intents[index][1])), "Attempt accounting differs")
        requested += sum(sizes)
    require(requested <= 54000, "Attempt ceiling exceeded")
    return dict(cursor=cursor, pending=pending, requested=requested, slots=len(quota.times),
                receipts=len(record["receipts"]), ready_for_cutover=False)


def verify(data, expected, pin, spool, workspace, *, key):
    """Verify a recovered checkpoint against external pins and the exact spool."""
    require(len(data) <= MAX_STATE and digest(data) == expected, "Untrusted recovery checkpoint")
    record = json.loads(data, object_pairs_hook=worker.c._unique_keys)
    require(record["version"] == 1 and record["pin"] == pin, "Unexpected handoff")
    require(record["receipts"] == stage.listing(spool), "Recovered spool differs")
    stage.private(workspace, directory=True)
    require(shutil.disk_usage(workspace).free > 51 * stage.GIB + MAX_STATE,
            "No restore margin")
    with tempfile.TemporaryDirectory(dir=workspace) as scratch:
        return _inspect(Path(scratch), record, spool, key)
