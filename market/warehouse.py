"""Publish immutable, replayable Parquet batches from the verified local collector vault."""
import fcntl
import json
import os
import re
import sys
import tempfile
import shutil
from datetime import datetime
from decimal import Decimal, localcontext
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "collector"
sys.path[:0] = [str(SOURCE / "backup"), str(SOURCE)]
import quality as q
import investigate
import universe

b, c = q.b, q.c
b.TOOLS = SOURCE  # Offline replay uses this checkout, never a program from the tar.
ROOT = b.BASE.parent / "Market"
START = "2026-01-01"
VERSION = 1
NUMBER = "DECIMAL(38,16)"
COMMON = """cadence VARCHAR, vintage DATE, completed TIMESTAMPTZ, received TIMESTAMPTZ,
            receipt VARCHAR, response VARCHAR, symbol VARCHAR"""
SCHEMA = {
    "bars": f"""{COMMON}, session DATE, open_price {NUMBER}, high {NUMBER}, low {NUMBER},
               close_price {NUMBER}, volume BIGINT, adjusted_close {NUMBER}""",
    "actions": f"""{COMMON}, session DATE, kind VARCHAR, usd {NUMBER}, split_terms VARCHAR,
                  declared DATE, recorded DATE, payable DATE""",
    "sources": f"""{COMMON}, kind VARCHAR, first_session DATE, through_date DATE,
                  original_rows INTEGER, included_rows INTEGER, flagged BOOLEAN""",
}


def number(value):
    # DuckDB can round when casting to a fixed scale. Never silently lose a digit.
    b.require(value.is_finite() and value.adjusted() < 22, "decimal overflow")
    with localcontext(prec=50):
        b.require(value == value.quantize(Decimal("1e-16")), "excess decimal precision")
    return format(value, "f")


def extract(folder, cadence):
    raw = (folder / "receipt.json").read_bytes()
    meta = json.loads(raw)
    receipt = c.sha(raw)
    rows = {name: [] for name in SCHEMA}
    coverage = {}
    symbols = {s: {} for s in c.SYMBOLS}
    plan = universe.PLAN if cadence == "daily" else [(s, k) for s in c.SYMBOLS for k in c.ENDPOINTS]
    for symbol, kind in plan:
        name = f"{symbol}-{kind}.json"
        data = (folder / name).read_bytes()
        source = meta["files"][name]
        b.require(c.sha(data) == source["sha256"], "response changed")
        common = dict(cadence=cadence, vintage=folder.name, completed=meta["completed"],
                      received=source["received"], receipt=receipt, response=source["sha256"], symbol=symbol)
        values = c.normalize(data, kind, meta["sessions"], meta["today"], include_dates=True)
        included = {day: v for day, v in values.items() if day >= START}
        rows["sources"].append(dict(**common, kind=kind, first_session=source["first"],
                                    through_date=source["through"], original_rows=source["rows"],
                                    included_rows=len(included), flagged=name in meta["flags"]))
        if cadence == "daily":
            # Keep the dashboard bound to this verified vintage without requiring
            # DuckDB in the research interpreter that re-pins the page.
            revision = source["revision"]
            coverage.setdefault(symbol, {})[kind] = dict(
                through=max(included, default=None) if kind == "eod" else source["through"],
                flagged=revision["review"], comparison=revision["status"], revisions=len(revision["changes"]),
            )
        if symbol in symbols:
            symbols[symbol][kind] = included
        if kind == "splits":
            terms = {item["date"]: item["split"] for item in json.loads(data)}
        for day, value in sorted(included.items()):
            if kind == "eod":
                opening, high, low, close, volume, adjusted = value
                rows["bars"].append(dict(**common, session=day, open_price=number(opening),
                    high=number(high), low=number(low), close_price=number(close),
                    volume=str(int(volume)), adjusted_close=number(adjusted)))
            else:
                div = value if kind == "div" else {}
                rows["actions"].append(dict(**common, session=day, kind=kind,
                    usd=number(div["unadjustedValue"]) if div else None,
                    split_terms=None if div else terms[day], declared=div.get("declarationDate"),
                    recorded=div.get("recordDate"), payable=div.get("paymentDate")))
    pairs = {s: (t["eod"], {d: row["unadjustedValue"] for d, row in t["div"].items()},
                 bool(t["splits"])) for s, t in symbols.items()}
    return rows, pairs, coverage


def engine():
    import duckdb
    db = duckdb.connect(config={"autoinstall_known_extensions": "false", "autoload_known_extensions": "false"})
    db.execute("SET TimeZone='UTC'")
    return db


def hashed(path, digest):
    b.require(path.is_file() and not path.is_symlink(), "missing object")
    data = path.read_bytes()
    b.require(c.sha(data) == digest, "changed object")
    return data


def publish(path, data):
    if not path.exists():
        c.write(path, data)
    b.require(hashed(path, c.sha(data)) == data, "content collision")


def partition(db, root, table, rows):
    # Use one vectorized cast per batch, including a typed empty actions table.
    db.execute(f"CREATE OR REPLACE TEMP TABLE part AS SELECT unnest(?::STRUCT({SCHEMA[table]})[], "
               "recursive := true)", [rows])
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "part.parquet"
        db.execute("COPY part TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(path)])
        delta = db.execute("""SELECT count(*) FROM (
            (FROM part EXCEPT ALL FROM read_parquet(?)) UNION ALL
            (FROM read_parquet(?) EXCEPT ALL FROM part))""", [str(path)] * 2).fetchone()[0]
        b.require(not delta and db.execute("FROM part SELECT count(*)").fetchone()[0] == len(rows),
                  "Parquet round trip failed")
        data = path.read_bytes()
    digest = c.sha(data)
    publish(root / (digest + ".parquet"), data)
    return dict(sha256=digest, rows=len(rows))


def load(root=ROOT, version=None):
    version = version if version is not None else (root / "CURRENT").read_text().strip()
    b.require(re.fullmatch(q.HASH, version), "invalid version")
    manifest = json.loads(hashed(root / (version + ".json"), version))
    b.require(manifest["format"] == VERSION and manifest["batches"], "unknown or empty market version")
    for batch in manifest["batches"].values():
        b.require(batch["tables"].keys() == SCHEMA.keys(), "missing table")
        for part in batch["tables"].values():
            digest = part["sha256"]
            b.require(re.fullmatch(q.HASH, digest), "invalid partition")
            hashed(root / (digest + ".parquet"), digest)
    return manifest


def connect(root=ROOT, version=None):
    """Query one verified manifest. Select whole batches so removed events stay removed."""
    manifest = load(root, version)
    db = engine()
    for table in SCHEMA:
        paths = [str(root / (item["tables"][table]["sha256"] + ".parquet"))
                 for item in manifest["batches"].values()]
        db.read_parquet(paths).create_view(table)
    for table in SCHEMA:
        db.execute(f"""CREATE MACRO {table}_at(stream, cutoff) AS TABLE
           SELECT * FROM query_table(CASE WHEN stream IN ('daily','weekly')
               THEN '{table}' ELSE error('Unknown stream') END) WHERE receipt = (
             SELECT receipt FROM sources WHERE cadence = stream AND completed <= cutoff
             ORDER BY completed DESC, vintage DESC LIMIT 1)""")
    return db


def checkpoint():
    data = c.read(b.BASE / "collector.json")
    status = c.read(b.BASE / "status.json")["collector"]
    b.require(status["ok"] is True and not status.get("pending") and
              status["snapshot"] == data["snapshot"] and re.fullmatch(q.HASH, data["snapshot"]) and
              data["snapshot"] in data["verified_ids"] and data["replay_checksum"] == b.replay_checksum(data),
              "collector checkpoint unavailable or inconsistent")
    return data


def builder():
    return b.fingerprint({path.name: c.sha(path.read_bytes()) for path in (
        Path(__file__), HERE / "investigate.py", HERE / "uv.lock", Path(q.__file__), Path(c.__file__),
        Path(b.__file__), Path(universe.__file__))})


def comparison_reference(tmp, calendar):
    # Anchor follow-up to the initial comparison even after a sampled paper reference arrives.
    pin = tmp / "pin"
    pin.mkdir()
    for name in ("reference.json", "reference.sha256"):
        b.require(not (q.ROOT / name).is_symlink(), "invalid comparison pin")
        (pin / name).write_bytes((q.ROOT / name).read_bytes())
    return q.reference(pin, calendar)


def build(root, state, tmp, old):
    b.require(shutil.disk_usage(root).free > 2 * b.GIB, "insufficient space for market restore")
    folder = tmp / "verified"
    restored = b.restored_evidence(state["snapshot"], state["digest"], folder)
    b.require(all(restored[k] == state[k] for k in ("history", "through")), "history mismatch")
    calendar = c.CALENDAR.read_text().splitlines()
    ref, digest = comparison_reference(tmp, calendar)
    files = {k: v for k, v in state["history"].items()
             if re.fullmatch(rf"(?:days|weeks)/{b.DATE}/receipt\.json", k)}
    previous = old.get("batches", {})
    b.protect_history({k: item["receipt"] for k, item in previous.items()}, files)
    b.require(not old or old["reference"] == digest, "comparison pin changed")
    code = builder()
    batches = {}
    observations = []
    with engine() as db:
        for key, sha in sorted(files.items()):
            path = folder / key
            cadence = "daily" if key.startswith("days/") else "weekly"
            rows, pairs, coverage = extract(path.parent, cadence)
            first = rows["sources"][0]
            b.require(first["receipt"] == sha, "receipt changed")
            observations.append((datetime.fromisoformat(first["completed"]), key, pairs))
            tables = previous[key]["tables"] if key in previous and old["builder"] == code else {
                table: partition(db, root, table, items) for table, items in rows.items()}
            batches[key] = dict(receipt=sha, completed=first["completed"], tables=tables)
            if coverage:
                batches[key]["coverage"] = coverage
    captures = [(key, pairs) for _, key, pairs in sorted(observations)]
    investigation = investigate.follow(captures, ref, q.weekly_ends(calendar))
    return dict(format=VERSION, builder=code, provider="EODHD", scope="secondary_review", start=START,
                snapshot=state["snapshot"], digest=state["digest"], calendar=c.CALENDAR_SHA256,
                reference=digest, through=state["through"], batches=batches, investigation=investigation)


def refresh(root=ROOT):
    root.mkdir(mode=0o700, exist_ok=True)
    b.require(not root.is_symlink() and not root.stat().st_mode & 0o077, "private directory required")
    fd = os.open(root / "writer.lock", os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = checkpoint()
        current = root / "CURRENT"
        b.require(not current.is_symlink(), "invalid CURRENT link")
        old = load(root) if current.exists() else {}
        if old and old["snapshot"] == state["snapshot"] and old["builder"] == builder():
            b.require(old["digest"] == state["digest"] and old["reference"] ==
                      (q.ROOT / "reference.sha256").read_text().strip(), "source pin changed")
            hashed(q.ROOT / "reference.json", old["reference"])
            return current.read_text().strip()
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            manifest = build(root, state, Path(tmp), old)
        body = json.dumps(manifest, sort_keys=True, indent=2, default=str).encode()
        version = c.sha(body)
        publish(root / (version + ".json"), body)
        load(root, version)
        b.require(checkpoint()["snapshot"] == state["snapshot"], "backup changed during refresh")
        pointer = tempfile.NamedTemporaryFile(dir=root, delete=False)
        try:
            with pointer:
                pointer.write((version + "\n").encode())
                pointer.flush()
                os.fsync(pointer.fileno())
            os.replace(pointer.name, current)
        finally:
            Path(pointer.name).unlink(missing_ok=True)
        c.sync_directory(root)
        return version


if __name__ == "__main__":
    os.umask(0o077)
    print(refresh())
