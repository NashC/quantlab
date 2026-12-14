"""Inventory the Historian entitlement and archive original responses. No research approvals."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import zlib
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import islice
from pathlib import Path

from quantlab.codec import digest
from quantlab.eodhd_history import _SSH, _backup_status
from quantlab.history_sources import _json
from quantlab.records import now

HOME = Path.home() / ".quantlab"
ROOT = HOME / "providers/eodhd/world"
FLOOR = 50 << 30
MAX = 32 << 20
SYMBOL = re.compile(r"[A-Za-z0-9^][A-Za-z0-9.^_+~-]{0,79}")
ENCODED_SYMBOL = re.compile(r"[A-Za-z0-9^][A-Za-z0-9.^_+~&-]{0,79}")
MARKET = re.compile("[A-Z0-9_-]{1,16}")
KINDS = ("eod", "div", "splits")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def capacity(home):
    # Allow for a complete simultaneous research restore, the incoming response and journal.
    roots = (home, home.parent / "..quantlab-trend-v1-2016-2025")
    restore = sum(p.stat().st_size for root in roots for p in root.rglob("*")
                  if p.is_file() and not p.is_symlink())
    free = shutil.disk_usage(home).free
    # Each new byte also increases the size of the restore.
    return dict(free_bytes=free, restore_bytes=restore, floor_bytes=FLOOR,
                additional_archive_bytes=max(0, (free - FLOOR - restore - (1 << 30)) // 2))


def space(home):
    require(capacity(home)["additional_archive_bytes"] > 0, "50 GiB floor or restore reserve reached")


def connection(path, *, create=False):
    require(not path.is_symlink(), "Unexpected database link")
    if not create:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        db.create_function("checked_json", 2, lambda blob, sha: inflate(blob,sha).decode("utf-8"))
        db.execute("""CREATE TEMP VIEW history_rows AS
            SELECT r.job, r.received, r.state, r.sha256, item.key AS ordinal,
                   item.value AS provider_json, 0 AS research_authorized
            FROM responses AS r, json_each(checked_json(r.original_zlib,r.sha256)) AS item
            WHERE r.job GLOB 'eod *' OR r.job GLOB 'div *' OR r.job GLOB 'splits *'""")
        return db
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS responses(
          job TEXT PRIMARY KEY, reserved TEXT NOT NULL UNIQUE, received TEXT NOT NULL,
          sha256 TEXT NOT NULL, rows INTEGER NOT NULL, state TEXT NOT NULL,
          issues TEXT NOT NULL, original_zlib BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS listings(
          market TEXT NOT NULL, population TEXT NOT NULL, ordinal INTEGER NOT NULL, code TEXT,
          name TEXT, venue TEXT, currency TEXT, asset_class TEXT, isin TEXT, supported INTEGER NOT NULL,
          PRIMARY KEY(market,population,ordinal));
        CREATE INDEX IF NOT EXISTS listings_id ON listings(market,code);
        CREATE TABLE IF NOT EXISTS batches(
          slot TEXT PRIMARY KEY, jobs TEXT NOT NULL, completed INTEGER NOT NULL);
        CREATE VIEW IF NOT EXISTS inventory AS
          SELECT job,reserved,received,sha256,rows,state,issues,length(original_zlib) AS compressed_bytes,
                 0 AS research_authorized FROM responses;
    """)
    return db


def issues(kind, rows):
    """Structural intake only. Retain empty, unexpected and questionable rows for review."""
    flags = Counter()
    if not rows:
        flags["empty"] += 1
    previous = None
    for row in rows:
        if not isinstance(row, dict):
            flags["invalid_row"] += 1
            continue
        if kind not in KINDS:
            pattern = MARKET if kind == "exchanges" else SYMBOL
            if not isinstance(row.get("Code"), str) or not pattern.fullmatch(row["Code"]):
                flags["unaddressable_code"] += 1
            continue
        try:
            day = date.fromisoformat(row["date"])
            if day.isoformat() != row["date"] or previous is not None and day <= previous:
                flags["date_order"] += 1
            previous = day
            if kind == "eod":
                op, high, low, close, adj, volume = [Decimal(str(row[k])) for k in
                    ("open", "high", "low", "close", "adjusted_close", "volume")]
                if not all(n.is_finite() for n in (op, high, low, close, adj, volume)):
                    flags["nonfinite"] += 1
                elif not (0 < low <= min(op, close) <= max(op, close) <= high and adj > 0 and volume >= 0):
                    flags["price_range"] += 1
                elif not volume:
                    flags["zero_volume"] += 1
            elif kind == "div":
                value = Decimal(str(row["unadjustedValue"]))
                if not row.get("currency") or not value.is_finite() or value <= 0:
                    flags["cash"] += 1
            else:
                a, b = map(Decimal, row["split"].split("/"))
                if not (a.is_finite() and b.is_finite() and a > 0 and b > 0 and a != b):
                    flags["split"] += 1
        except (KeyError, ValueError, TypeError, ArithmeticError, AttributeError):
            flags["invalid_fields"] += 1
    return dict(flags)


def listing_rows(job, rows):
    kind, market = job.split()
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            row = {}
        fields = tuple(row.get(k) if isinstance(row.get(k), str) else None
                       for k in ("Code", "Name", "Exchange", "Currency", "Type", "Isin"))
        yield (market, kind, i, *fields, int(bool(SYMBOL.fullmatch(fields[0] or ""))))


def decode(raw):
    require(0 < len(raw) <= MAX, "Unexpected response size")
    rows = _json(raw)
    require(isinstance(rows, list), "Expected a provider JSON array")
    return rows


def save(db, job, meta, raw, *, group=None, index=0):
    require(meta["status"] == "ok" and meta["job"] == job and digest(raw) == meta["sha256"],
            "Unbound response or digest mismatch")
    start, end = (datetime.fromisoformat(meta[k]) for k in ("reserved", "received"))
    require(start.utcoffset() == end.utcoffset() == timedelta(0) and start.date() == end.date()
            and start <= end <= now() + timedelta(seconds=5), "Invalid receipt time")
    rows = decode(raw)
    kind = job.split()[0]
    flags = issues(kind, rows)
    with db:
        if group is not None:
            slot = meta["slot"]
            require(group[index] == job and datetime.fromisoformat(slot) <= start, "Invalid group binding")
            if index == 0:
                db.execute("INSERT INTO batches VALUES (?,?,1)", (slot,json.dumps(group)))
            else:
                require(db.execute("""UPDATE batches SET completed=completed+1
                        WHERE slot=? AND jobs=? AND completed=?""",
                        (slot,json.dumps(group),index)).rowcount==1, "Out of sequence group")
        db.execute("INSERT INTO responses VALUES (?,?,?,?,?,?,?,?)", (job,meta["reserved"],meta["received"],
                   digest(raw),len(rows),"REVIEW" if flags else "STORED",json.dumps(flags,sort_keys=True),
                   zlib.compress(raw, 6)))
        if kind in ("active","delisted"):
            db.executemany("INSERT INTO listings VALUES (?,?,?,?,?,?,?,?,?,?)", listing_rows(job, rows))


def inflate(blob, sha):
    decoder = zlib.decompressobj()
    raw = decoder.decompress(blob, MAX+1)
    require(decoder.eof and not decoder.unused_data and len(raw) <= MAX and digest(raw) == sha,
            "Damaged archived response")
    return raw


def original(blob, sha):
    return decode(inflate(blob,sha))


def batches(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='batches'").fetchone():
        for slot, manifest, n in db.execute("SELECT slot,jobs,completed FROM batches"):
            group = _json(manifest)
            require(isinstance(group,list) and 1 <= n <= len(group) <= 400 and len(group)>=2
                    and all(isinstance(j,str) and j.split(' ')[0] in KINDS for j in group)
                    and len(set(group)) == len(group) and json.dumps(group)==manifest, "Invalid batch")
            yield slot, group, n


def verify(db, *, prior=None):
    """Replay all rows, or reuse prior history checks only for a byte-identical prefix."""
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity failure")
    skip = 0 if prior is None else prior["responses"]
    require(type(skip) is int and (prior is None or skip > 0), "Invalid audit prefix")
    fingerprint = hashlib.sha256()
    total = 0
    count = 0
    for job,sha,n,state,reported,blob,reserved,received in db.execute(
            "SELECT job,sha256,rows,state,issues,original_zlib,reserved,received FROM responses ORDER BY rowid"):
        total += 1
        fields = [job,sha,n,state,reported,reserved,received,digest(blob)]
        fingerprint.update(json.dumps(fields, separators=(",",":")).encode()+b"\n")
        if total == skip:
            require(fingerprint.hexdigest() == prior["sha256"], "Previously audited archive changed")
        a, b = datetime.fromisoformat(reserved), datetime.fromisoformat(received)
        require(a.utcoffset() == b.utcoffset() == timedelta(0) and a.date() == b.date()
                and a <= b <= now() + timedelta(seconds=5), "Bad archived receipt time")
        kind = job.split()[0]
        if total <= skip and kind in KINDS:
            continue
        rows = original(blob, sha)
        flags = issues(kind,rows)
        require(n == len(rows) and json.loads(reported) == flags and state == ("REVIEW" if flags else "STORED"),
                "Review differs from original")
        if kind in ("active","delisted"):
            found = db.execute("SELECT * FROM listings WHERE market=? AND population=? ORDER BY ordinal",
                               (job.split()[1],kind))
            require(all(a == b for a,b in zip(found,listing_rows(job,rows),strict=True)), "Catalogue changed")
            count += n
        elif job != "exchanges":
            parts = job.split(" ")
            require(len(parts)==3 and kind in KINDS and ENCODED_SYMBOL.fullmatch(parts[2])
                    and db.execute("SELECT 1 FROM listings WHERE market=? AND code=?",parts[1:]).fetchone(),
                "Unbound history job")
    require(total >= skip, "Previously audited archive truncated")
    require(db.execute("SELECT count(*) FROM listings").fetchone()[0] == count, "Unbound listings")
    allowed = set(catalog(db)) | {"exchanges"}
    for (job,) in db.execute("SELECT job FROM responses"):
        require(job in allowed or job.split()[0] in KINDS, "Unknown catalogue request")
    bound = set()
    for slot, group, n in batches(db):
        previous = datetime.fromisoformat(slot)
        require(previous.utcoffset() == timedelta(0), "Invalid slot")
        for job in group[:n]:
            times = db.execute("SELECT reserved,received FROM responses WHERE job=?",(job,)).fetchone()
            require(times and job not in bound, "Missing or reused batch member")
            start, end = map(datetime.fromisoformat,times)
            require(previous.date() == start.date() and previous <= start, "Batch chronology changed")
            previous = end
            bound.add(job)
    return dict(responses=total, sha256=fingerprint.hexdigest())


def addressable(db):
    # Preserve the original intake flags. Four names in the first catalogue require
    # percent-encoded ampersands, which the updated Pi helper can also address.
    return {code for (code,) in db.execute("SELECT DISTINCT code FROM listings WHERE supported=0")
            if code and ENCODED_SYMBOL.fullmatch(code)}


def catalog(db):
    entry = db.execute("SELECT original_zlib,sha256 FROM responses WHERE job='exchanges'").fetchone()
    if not entry:
        return ["exchanges"]
    rows = original(*entry)
    require(rows and not issues("exchanges", rows), "Review the exchange list")
    markets = {r["Code"] for r in rows}
    require(len(markets) == len(rows), "Duplicate exchange code")
    # INDX is a documented symbol namespace absent from exchanges-list.
    priority = ["US", "INDX", "FOREX", "CC", "EUFUND", "LSE", "TO", "XETRA"]
    markets.add("INDX")
    names = [s for s in priority if s in markets] + sorted(markets - set(priority))
    return ["active US", "delisted US"] * int("US" in markets) + [
        kind+" "+s for kind in ("active","delisted") for s in names if s != "US"]


def jobs(db):
    seen = {r[0] for r in db.execute("SELECT job FROM responses")}
    for job in catalog(db):
        if job not in seen:
            yield job
    # The vendor addresses by code plus exchange. Preserve both membership lists.
    # One response for an ambiguous code cannot establish continuous instrument identity.
    keys = db.execute("""SELECT market,code FROM listings WHERE supported=1 OR instr(code,'&')>0
        GROUP BY market,code ORDER BY market!='US',
        min(CASE WHEN asset_class='ETF' THEN 0 WHEN population='delisted' THEN 1 ELSE 2 END),market,code""")
    extra = addressable(db)
    for market, code in keys:
        if not SYMBOL.fullmatch(code) and code not in extra:
            continue
        for kind in KINDS:
            job = f"{kind} {market} {code}"
            if job not in seen:
                yield job


def intake_summary(records):
    """Separate transport completeness from structural checks on the saved rows."""
    prices = dict(nonempty=0, empty=0, unflagged=0, zero_volume_only=0, other_flags=0, rows=0)
    events = {k: dict(nonempty=0, empty=0, flagged_nonempty=0) for k in KINDS[1:]}
    samples = []
    flag_counts = Counter()
    examples = []
    total = 0
    for job, n, issues_json in records:
        kind = job.split(" ",1)[0]
        if kind not in KINDS:
            continue
        total += 1
        flags = json.loads(issues_json)
        if kind == "eod":
            prices["rows"] += n
            prices["nonempty" if n else "empty"] += 1
            if not n:
                if len(samples) < 10:
                    samples.append(job)
            elif not flags:
                prices["unflagged"] += 1
            elif set(flags) == {"zero_volume"}:
                prices["zero_volume_only"] += 1
            else:
                prices["other_flags"] += 1
                if len(examples) < 10:
                    examples.append(dict(job=job, rows=n, issues=flags))
            if n:
                flag_counts.update(flags)
        else:
            events[kind]["nonempty" if n else "empty"] += 1
            events[kind]["flagged_nonempty"] += int(bool(n and flags))
    return dict(responses=total, prices=prices, empty_price_examples=samples,
                price_issue_counts=dict(flag_counts), other_price_examples=examples,
                events=events, research_authorized=False)


def summary(db):
    seen = {r[0] for r in db.execute("SELECT job FROM responses")}
    pending = [j for j in catalog(db) if j not in seen]
    n, unsupported = db.execute("SELECT count(*),count(*) FILTER(WHERE supported=0) FROM listings").fetchone()
    keys, collisions = db.execute("""SELECT count(*),count(*) FILTER(WHERE n>1) FROM (
        SELECT market,code,count(*) n FROM listings WHERE supported=1 GROUP BY market,code)""").fetchone()
    extra = addressable(db)
    for code,k in db.execute("SELECT code,count(*) FROM listings WHERE supported=0 GROUP BY market,code"):
        if code in extra:
            keys += 1
            collisions += int(k>1)
            unsupported -= k
    finished = sum(j.split()[0] in KINDS for j in seen)
    return dict(responses=len(seen), catalogue_pending=len(pending), listings=n, unsupported=unsupported,
                intake=intake_summary(db.execute("SELECT job,rows,issues FROM responses ORDER BY rowid DESC")),
                catalogue_enumerated=not pending,
                ambiguous_addresses=collisions, addresses=keys, data_responses=finished,
                remaining_calls_known=len(pending)+3*keys-finished, research_authorized=False,
                review=db.execute("SELECT count(*) FROM responses WHERE state='REVIEW'").fetchone()[0],
                next_job=next(jobs(db),None))


def transfer(job):
    try:
        p = subprocess.run((*_SSH[:-1], "/opt/quantlab-collector/run-historian.sh"),
                           input=(job+"\n").encode("ascii"), capture_output=True, check=True, timeout=260)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Pi Historian request failed. Check sudo, entitlement, quota and transport") from None
    header, sep, body = p.stdout.partition(b"\n")
    require(sep and len(header)<=1024, "Invalid Pi frame")
    meta = _json(header)
    return meta, body


def request(job):
    meta, body = transfer(job)
    if meta["status"] == "http":
        raise ValueError(f"{job} stopped at provider HTTP {int(meta['code'])}")
    require(meta["status"] == "ok", "Stopped at quota")
    return meta, body


class IncompleteGroup(ValueError):
    """The Pi ended a group at a valid frame boundary."""

    def __init__(self, completed, message):
        super().__init__(message)
        self.completed = completed


def receive_group(db, group, *, reply=None):
    result, body = transfer(json.dumps(group)) if reply is None else reply
    offset = 0
    slot = previous = None
    for i,job in enumerate(group):
        if offset == len(body):
            if result["status"] == "http":
                raise IncompleteGroup(i, f"{job} stopped at provider HTTP {int(result['code'])}")
            raise IncompleteGroup(i, f"Group stopped before {job}. Check quota, runtime and response size")
        end = body.find(b"\n",offset,offset+1024)
        require(end > offset, "Invalid group frame")
        meta = _json(body[offset:end])
        if slot is None:
            slot = meta["slot"]
            previous = datetime.fromisoformat(slot)
        sent = datetime.fromisoformat(meta["reserved"])
        require(meta["slot"] == slot and previous.utcoffset() == timedelta(0)
                and previous.date() == sent.date() and previous <= sent, "Invalid group receipt")
        previous = datetime.fromisoformat(meta["received"])
        size = meta["length"]
        require(type(size) is int and 0 < size <= MAX and end+1+size <= len(body), "Truncated group")
        offset = end+1+size
        save(db,job,meta,body[end+1:offset],group=group,index=i)
    require(offset == len(body) and result == dict(status="group",count=len(group)), "Group framing changed")
    return meta


def acquire(db, limit, data=False, defer=(), batch_size=1):
    used = 0
    while used < limit:
        before = used
        queue = (j for j in jobs(db) if j=="exchanges" or j.split()[1] not in defer)
        for job in queue:
            if used >= limit or not data and job.split()[0] in KINDS:
                return used
            space(HOME)
            _backup_status(HOME, now())
            group = [job]
            if job.split()[0] in KINDS:
                group.extend(islice(queue,min(limit-used,batch_size)-1))
            if len(group)>1:
                meta = receive_group(db,group)
            else:
                meta,body = request(job)
                save(db,job,meta,body)
            used += len(group)
            if meta["available_before"] <= 1:
                return used
        if used == before:
            break
    return used


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vintage", type=date.fromisoformat)
    parser.add_argument("--max-calls", type=int, default=0, choices=range(80001), metavar="0..80000")
    parser.add_argument("--batch-size", type=int, default=1, choices=range(1,401), metavar="1..400")
    parser.add_argument("--include-history", action="store_true")
    parser.add_argument("--defer-market", action="append", default=[], metavar="CODE",
                        help="Skip this market for this invocation only. It stays on the pending list.")
    args = parser.parse_args()
    os.umask(0o077)
    write = args.max_calls > 0
    require(args.vintage <= now().date(), "Future vintage")
    path = ROOT / (args.vintage.isoformat()+".sqlite")
    if write:
        space(HOME)
        _backup_status(HOME,now())
        ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(ROOT.resolve()==ROOT, "Unexpected archive link")
    with (ROOT/".lock").open("a" if write else "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = connection(path,create=write)
        try:
            verify(db)
            require(all(MARKET.fullmatch(s) for s in args.defer_market), "Invalid deferred market")
            used = acquire(db,args.max_calls,args.include_history,args.defer_market,args.batch_size) if write else 0
            if write:
                verify(db)
            print(json.dumps(dict(summary(db),new_responses=used, capacity=capacity(HOME)),indent=2))
        finally:
            db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as exc:
        sys.exit(f"Historian stopped: {exc}")
