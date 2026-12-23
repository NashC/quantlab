"""Recreate only the requested US histories from the reviewed append-only receipt prefix."""
from collections import defaultdict
from contextlib import closing, contextmanager
import hashlib

import duckdb

from quantlab import historian as h, world_database as world
from quantlab.codec import json_bytes

COUNT = 304038
LINEAGE = "a568dc1a8d9658aff60d8d1b17761e42104775067861ba0a9174522622de241b"


def checked_subset(db, jobs, count, lineage):
    # Materialize the selected payloads and compare their metadata to the exact
    # ordered checkpoint. Later append-only deliveries cannot change this scope.
    selected = {}
    for job in sorted(jobs):
        row = db.execute(f"SELECT {world.COLUMNS} FROM responses WHERE job=? AND rowid<=?",
                         (job,count)).fetchone()
        h.require(row is not None,"Missing original capture")
        selected[job] = row
    hasher = hashlib.sha256()
    last = 0
    while last<count:
        batch = db.execute("""SELECT rowid,job,sha256,rows,state,issues,reserved,received
            FROM responses WHERE rowid>? AND rowid<=? ORDER BY rowid LIMIT 4096""",
            (last,count)).fetchall()
        h.require(batch,"Truncated receipt sequence")
        for fields in batch:
            last += 1
            h.require(fields[0]==last,"Discontinuous receipt sequence")
            if fields[1] in selected:
                h.require(selected[fields[1]][:-1]==fields,"Receipt changed")
            hasher.update(json_bytes(fields))
    h.require(hasher.hexdigest()==lineage,"Different receipt prefix")
    return selected


@contextmanager
def open_panel(codes, *, checkpoint=None):
    """Keep the pilot pin by default. Explicit pins are (count, receipt lineage)."""
    count, lineage = (COUNT, LINEAGE) if checkpoint is None else checkpoint
    h.require(type(count) is int and count > 0 and isinstance(lineage, str)
              and len(lineage) == 64, "Invalid archive checkpoint")
    codes = list(codes)
    h.require(0<len(codes)<=100 and len(set(codes))==len(codes)
              and all(h.ENCODED_SYMBOL.fullmatch(c) for c in codes),"Invalid pilot addresses")
    dirs = {"active US","delisted US"}
    jobs = dirs | {f"{kind} US {code}" for code in codes for kind in ("eod","div","splits")}
    with closing(h.connection(h.ROOT/"2026-12-13.sqlite")) as src:
        selected = checked_subset(src,jobs,count,lineage)
    with duckdb.connect(":memory:") as db:
        db.execute(world.DDL)
        for item in selected.values():
            receipt, rows = world.checked(item,dirs)
            batch = defaultdict(list)
            world.stage(batch,receipt,rows)
            for table, records in batch.items():
                world.append(db,table,records)
        yield db
