"""Incrementally screen and normalize a local, append-only Historian vintage. Offline only."""

import argparse
import hashlib
import json
import os
import shutil
import time
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import duckdb
import pandas as pd

from quantlab import historian as h
from quantlab.world_screen import SCREEN_VERSION, _number, screen

SCHEMA = 2
ALL_ZERO_BAR_RULE_VERSION = 1
ALL_ZERO_BAR = " AND ".join(f"{field}=0" for field in (
    "open_price", "high", "low", "close_price", "adjusted_close", "volume",
))
CLEAN_PRICE_VIEW = f"""CREATE VIEW world_clean_prices AS
    SELECT * FROM world_prices WHERE ({ALL_ZERO_BAR}) IS NOT TRUE"""
DEFAULT = Path.home() / "Library/Application Support/QuantLab/Market/Historian"
TABLES = {"eod": "prices", "div": "distributions", "splits": "splits"}
IMMUTABLE = ("receipts", "listings", *TABLES.values(), "rejects")
COLUMNS = "rowid, job, sha256, rows, state, issues, reserved, received, original_zlib"
DDL = """
CREATE TABLE checkpoint(vintage VARCHAR, format_version INTEGER, screen_version INTEGER,
                        responses BIGINT, prefix_sha256 VARCHAR, table_checks VARCHAR);
CREATE TABLE receipts(id BIGINT PRIMARY KEY, job VARCHAR UNIQUE, kind VARCHAR, market VARCHAR, code VARCHAR,
                      sha256 VARCHAR, source_rows INTEGER, intake_state VARCHAR, issues VARCHAR,
                      reserved VARCHAR, received VARCHAR);
CREATE TABLE listings(id BIGINT, market VARCHAR, population VARCHAR, ordinal INTEGER, code VARCHAR,
                      name VARCHAR, venue VARCHAR, currency VARCHAR, asset_class VARCHAR, isin VARCHAR,
                      addressable BOOLEAN);
CREATE TABLE prices(id BIGINT, ordinal INTEGER, session DATE, open_price DECIMAL(38,16),
                    high DECIMAL(38,16), low DECIMAL(38,16), close_price DECIMAL(38,16),
                    adjusted_close DECIMAL(38,16), volume DECIMAL(38,16));
CREATE TABLE distributions(id BIGINT, ordinal INTEGER, ex_date DATE, currency VARCHAR,
                    original_amount DECIMAL(38,16), adjusted_amount DECIMAL(38,16),
                    declared VARCHAR, recorded VARCHAR, payable VARCHAR, period VARCHAR);
CREATE TABLE splits(id BIGINT, ordinal INTEGER, ex_date DATE, terms VARCHAR);
CREATE TABLE rejects(id BIGINT, ordinal INTEGER, reason VARCHAR);
CREATE TABLE findings(market VARCHAR, code VARCHAR, severity VARCHAR, kind VARCHAR,
                      reason VARCHAR, occurrences INTEGER, detail VARCHAR);
CREATE VIEW coverage AS
WITH sources AS (
    SELECT market, code, count(*) endpoints,
           max(source_rows) FILTER (kind='eod') price_rows,
           max(source_rows) FILTER (kind='div') dividend_rows,
           max(source_rows) FILTER (kind='splits') split_rows
    FROM receipts WHERE code IS NOT NULL GROUP BY market,code
), flags AS (
    SELECT market, code, count(*) findings, bool_or(severity='BLOCK') blocked,
           bool_or(severity='REVIEW') review
    FROM findings GROUP BY market,code
)
SELECT s.*, coalesce(f.findings,0) findings,
       CASE WHEN endpoints<3 THEN 'PARTIAL' WHEN blocked THEN 'BLOCK'
            WHEN review THEN 'REVIEW' ELSE 'SCREENED' END AS screen_status,
       false AS research_authorized
FROM sources s LEFT JOIN flags f USING(market,code);
CREATE VIEW quality_queue AS
SELECT c.*, f.severity, f.kind, f.reason, f.occurrences, f.detail
FROM coverage c JOIN findings f USING(market,code);
"""


def initialize(db, vintage):
    db.execute("BEGIN")
    db.execute(DDL)
    for table in TABLES.values():
        db.execute(f"""CREATE VIEW world_{table} AS
            SELECT r.market,r.code,t.*,r.sha256,r.received,c.screen_status,c.research_authorized
            FROM {table} t JOIN receipts r USING(id) JOIN coverage c USING(market,code)""")
    db.execute(CLEAN_PRICE_VIEW)
    db.execute("INSERT INTO checkpoint VALUES (?,?,?,0,?,?)",
               [vintage, SCHEMA, SCREEN_VERSION, hashlib.sha256().hexdigest(), table_checks(db)])
    db.commit()


def check_schema(db):
    # Compare DuckDB's own canonical SQL. A replaced view can misstate quality
    # or research authorization even when every underlying row is intact.
    def definitions(conn):
        return conn.execute("""
            SELECT sql FROM duckdb_tables() WHERE NOT internal AND schema_name='main'
            UNION ALL
            SELECT sql FROM duckdb_views() WHERE NOT internal AND schema_name='main'
            ORDER BY 1""").fetchall()

    with duckdb.connect() as clean:
        initialize(clean, "template")
        expected = definitions(clean)
        clean_view, = clean.execute("""
            SELECT sql FROM duckdb_views() WHERE schema_name='main' AND view_name='world_clean_prices'
        """).fetchall()
        actual = definitions(db)
        if actual == expected:
            return True
        # Legacy v2 files remain readable alongside projections with the additive view.
        h.require(actual == [definition for definition in expected if definition != clean_view],
                  "Unexpected database tables or views")
        return False


def append(db, table, rows):
    if not rows:
        return
    # Explicit target types avoid inferring a decimal scale from the first few rows.
    db.register("incoming", pd.DataFrame(rows, dtype=object))
    try:
        db.execute(f"INSERT INTO {table} SELECT * FROM incoming")
    finally:
        db.unregister("incoming")


def numeric(value):
    if type(value) not in (Decimal, int, str):
        raise ValueError("Invalid number")
    n = _number(value)
    if n.adjusted() >= 22 or n.as_tuple().exponent < -16:
        raise ValueError("Outside exact decimal representation")
    return format(n, "f")


def normalized(kind, row):
    if not isinstance(row, dict):
        raise ValueError("Expected object")
    day = row["date"]
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("Expected ISO date")
    if kind == "eod":
        return (day, *(numeric(row[k]) for k in ("open", "high", "low", "close", "adjusted_close", "volume")))
    if kind == "splits":
        if not isinstance(row["split"], str):
            raise ValueError("Expected split terms")
        return day, row["split"]
    fields = [row.get(k) for k in ("declarationDate", "recordDate", "paymentDate", "period")]
    if not isinstance(row["currency"], str) or any(x is not None and not isinstance(x, str) for x in fields):
        raise ValueError("Unexpected distribution fields")
    return (day, row["currency"], numeric(row["unadjustedValue"]),
            None if row.get("value") is None else numeric(row["value"]), *fields)


def entries(source, after, through):
    # Finalize each SELECT before CPU work. Do not hold a SQLite read transaction
    # over the downloader's commits. The source only appends, with contiguous ids.
    while after < through:
        page = source.execute(f"SELECT {COLUMNS} FROM responses WHERE rowid>? AND rowid<=? "
                              "ORDER BY rowid LIMIT 12", (after, through)).fetchall()
        h.require(page, "Source truncated during read")
        for item in page:
            after += 1
            h.require(item[0] == after, "Noncontiguous archive")
            yield item


def fingerprint(hasher, item):
    fields = [*item[1:-1], h.digest(item[-1])]
    hasher.update(json.dumps(fields, separators=(",", ":")).encode() + b"\n")


def checked(item, catalog):
    i, job, sha, count, state, reported, reserved, received, blob = item
    kind, *address = job.split(" ")
    if kind in h.KINDS:
        h.require(len(address) == 2 and h.MARKET.fullmatch(address[0])
                  and h.ENCODED_SYMBOL.fullmatch(address[1]), "Invalid history address")
    else:
        h.require(job == "exchanges" or job in catalog, "Unknown directory")
    start, end = map(datetime.fromisoformat, (reserved, received))
    h.require(start.utcoffset() == end.utcoffset() == timedelta(0)
              and start.date() == end.date() and start <= end <= h.now() + timedelta(seconds=5),
              "Invalid source receipt")
    rows = h.original(blob, sha)
    flags = h.issues(kind, rows)
    h.require(len(rows) == count and json.loads(reported) == flags
              and state == ("REVIEW" if flags else "STORED"), "Intake changed")
    receipt = (i, job, kind, *(address + [None] * (2-len(address))), sha, count, state, reported, reserved, received)
    return receipt, rows


def stage(batch, receipt, rows):
    i, job, kind = receipt[:3]
    batch["receipts"].append(receipt)
    if kind in ("active", "delisted"):
        for listing in h.listing_rows(job, rows):
            batch["listings"].append((i, *listing[:-1], bool(h.ENCODED_SYMBOL.fullmatch(listing[3] or ""))))
    elif kind in TABLES:
        for ordinal, row in enumerate(rows):
            try:
                fields = normalized(kind, row)
            except (TypeError, KeyError, ValueError, InvalidOperation):
                batch["rejects"].append((i, ordinal, "invalid_fields_or_precision"))
            else:
                batch[TABLES[kind]].append((i, ordinal, *fields))


def rescreen(db, source, first, histories, *, verify=False):
    # A late active or delisted directory can change earlier identity assessments.
    db.execute("""CREATE TEMP TABLE candidates AS
        SELECT row_number() OVER () AS seq, market, code FROM (
        SELECT DISTINCT market,code FROM receipts
        WHERE code IS NOT NULL AND (id>=? OR market IN
          (SELECT market FROM receipts WHERE id>=? AND kind IN ('active','delisted'))))""", [first, first])
    if verify and first == 1:
        h.require(not db.execute("SELECT 1 FROM findings ANTI JOIN candidates USING(market,code) LIMIT 1")
                  .fetchone(), "Unbound findings")
    count, = db.execute("SELECT count(*) FROM candidates").fetchone()
    for start in range(0, count, 2000):
        db.execute("""CREATE TEMP TABLE affected AS SELECT market,code FROM candidates
                      WHERE seq>? AND seq<=?""", [start, start + 2000])
        _screen_chunk(db, source, histories, verify)
        db.execute("DROP TABLE affected")
    db.execute("DROP TABLE candidates")


def _screen_chunk(db, source, histories, verify):
    listing_map = defaultdict(list)
    result = db.execute("""SELECT l.* EXCLUDE (id) FROM listings l JOIN affected USING(market,code)
                           ORDER BY l.market,l.code,l.population,l.ordinal""")
    names = [col[0] for col in result.description]
    for row in result.fetchall():
        listing = dict(zip(names, row, strict=True))
        listing_map[listing["market"], listing["code"]].append(listing)
    directories = {r[0] for r in db.execute("SELECT job FROM receipts WHERE code IS NULL").fetchall()}

    receipts = db.execute("""SELECT market,code,kind,r.id,sha256, count(x.ordinal)
        FROM receipts r JOIN affected USING(market,code) LEFT JOIN rejects x USING(id)
        GROUP BY ALL ORDER BY market,code,kind""").fetchall()
    groups = defaultdict(list)
    for market, code, *rest in receipts:
        groups[market, code].append(rest)
    findings = []
    for key, group in groups.items():
        market, code = key
        h.require(listing_map[key], "History has no matching directory entry")
        panel = {}
        for kind, i, sha, rejects in group:
            if i in histories:
                panel[kind] = histories[i]
            else:
                blob, = source.execute("SELECT original_zlib FROM responses WHERE rowid=?", [i]).fetchone()
                panel[kind] = h.original(blob, sha)
            if rejects:
                findings.append((*key, "BLOCK", kind, "rejected_rows", rejects, "See rejects by receipt and ordinal"))
        if any(f"{pop} {market}" not in directories for pop in ("active", "delisted")):
            findings.append((*key, "REVIEW", "address", "directory_pending", 1, "Incomplete membership evidence"))
        findings.extend((*key, *f) for f in screen(market, code, listing_map[key], panel))
    if verify:
        actual = db.execute("SELECT f.* FROM findings f JOIN affected USING(market,code) ORDER BY ALL").fetchall()
        h.require(sorted(findings) == actual, "Screen findings differ from replay")
    else:
        db.execute("DELETE FROM findings USING affected a WHERE findings.market=a.market AND findings.code=a.code")
        append(db, "findings", findings)


def room(folder, restore):
    # Leave the downloader its restore reserve, one GiB margin and two GiB for
    # concurrent growth, temporary pages, a bounded import and checkpoint.
    h.require(shutil.disk_usage(folder).free >= h.FLOOR + restore + (3 << 30),
              "Insufficient room for database, restore and 50 GiB floor")


def table_checks(db, first=None):
    """Detect accidental edits between runs. Independent source replay remains authoritative."""
    previous = {} if first is None else json.loads(db.execute("SELECT table_checks FROM checkpoint").fetchone()[0])
    checks = {}
    for table in (*IMMUTABLE, "findings"):
        # Findings can be replaced when a new endpoint arrives. All other rows
        # are append-only, so only hash their new ranges inside each transaction.
        incremental = first is not None and table != "findings"
        statement = f"SELECT count(*), coalesce(sum(hash(t)::HUGEINT),0) FROM {table} t"
        if incremental:
            count, total = db.execute(statement + " WHERE id>=?", [first]).fetchone()
            old_count, old_total = previous[table]
            checks[table] = [old_count + count, old_total + total]
        else:
            checks[table] = db.execute(statement).fetchone()
    return json.dumps(checks, sort_keys=True)


def publish(db, source, batch, histories, prefix, folder, restore):
    room(folder, restore)
    db.execute("BEGIN")
    try:
        for table, rows in batch.items():
            append(db, table, rows)
        first = batch["receipts"][0][0]
        rescreen(db, source, first, histories)
        db.execute("UPDATE checkpoint SET responses=?, prefix_sha256=?, table_checks=?",
                   [batch["receipts"][-1][0], prefix, table_checks(db, first)])
        reconcile(db, first)
        room(folder, restore)
        db.commit()
    except Exception:
        db.rollback()
        raise


def reconcile(db, first=1):
    """Check row accounting by endpoint, including malformed records and empty lists."""
    for kind, table in (("active", "listings"), *TABLES.items()):
        where = "kind IN ('active','delisted')" if table == "listings" else f"kind='{kind}'"
        mismatch = db.execute(f"""
          WITH actual AS (SELECT id,count(*) n FROM {table} WHERE id>=? GROUP BY id),
               expected AS (SELECT id,source_rows FROM receipts WHERE id>=? AND {where}),
               omitted AS (SELECT id,count(*) rejected FROM rejects WHERE id>=? GROUP BY id)
          SELECT count(*) FROM expected FULL JOIN actual USING(id) LEFT JOIN omitted USING(id)
          WHERE source_rows IS NULL OR source_rows != coalesce(n,0)+coalesce(rejected,0)""",
          [first]*3).fetchone()[0]
        h.require(not mismatch, f"Row count mismatch for {table}")
    h.require(db.execute("SELECT count(*) FROM receipts").fetchone() ==
              db.execute("SELECT responses FROM checkpoint").fetchone(), "Receipt count mismatch")


def summary(db):
    vintage, schema, version, total, prefix, _ = db.execute("SELECT * FROM checkpoint").fetchone()
    status = dict(db.execute("SELECT screen_status,count(*) FROM coverage GROUP BY 1").fetchall())
    counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("listings", *TABLES.values(), "rejects", "findings")}
    return dict(vintage=vintage, schema=schema, screen_version=version, responses=total, prefix_sha256=prefix,
                addresses=status, rows=counts, research_authorized=False)


def compare_batch(db, batch):
    """Replay source fields into typed temp tables and compare multisets in both directions."""
    first, last = batch["receipts"][0][0], batch["receipts"][-1][0]
    for table in IMMUTABLE:
        db.execute(f"CREATE TEMP TABLE expected AS SELECT * FROM {table} LIMIT 0")
        append(db, "expected", batch[table])
        differences = db.execute(f"""
            WITH actual AS (SELECT * FROM {table} WHERE id BETWEEN ? AND ?)
            (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual)
            UNION ALL
            (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
            LIMIT 1""", [first, last]).fetchone()
        h.require(differences is None, f"Replay mismatch in {table} for receipts {first} to {last}")
        db.execute("DROP TABLE expected")


def _projection_key(checkpoint):
    # Also bind the table checks (including mutable findings) and both format versions.
    return h.digest(json.dumps(checkpoint, separators=(",", ":")).encode())


def _replay_rows(db, source, after, target, hasher, catalog):
    """Independently decode the committed tail, including late changes to old screens."""
    batch, size = defaultdict(list), 0
    for item in entries(source, after, target):
        receipt, rows = checked(item, catalog)
        fingerprint(hasher, item)
        stage(batch, receipt, rows)
        size += len(rows)
        if size >= 100_000 or len(batch["receipts"]) >= 600 or item[0] == target:
            compare_batch(db, batch)
            batch, size = defaultdict(list), 0
    (saved,) = db.execute("SELECT * FROM checkpoint").fetchall()
    h.require(target > 0 and saved[3:5] == (target, hasher.hexdigest()), "Source fingerprint mismatch")
    for table in IMMUTABLE:
        h.require(not db.execute(f"SELECT 1 FROM {table} WHERE id IS NULL OR id NOT BETWEEN 1 AND ? "
                                 "LIMIT 1", [target]).fetchone(), "Unbound database rows")
    rescreen(db, source, after + 1, {}, verify=True)
    reconcile(db)
    h.require(table_checks(db) == saved[5], "Checkpoint checks differ from replay")


def refresh(source_path, output, *, limit=None, verify=False, replay_base=None, install_clean_view=False):
    """The monitor may supply a key from its last independent projection replay.

    Reuse requires an exact starting checkpoint match and the normal full source
    prefix and table checks. A mismatch leaves verified false for full fallback.
    """
    h.require(not verify or replay_base is None, "Full replay cannot skip receipts")
    h.require(not verify or not install_clean_view, "Read-only replay cannot install the cleaned price view")
    h.require(limit is None or limit > 0, "Limit must be positive")
    h.require(not verify or limit is None, "Verification always covers the full loaded prefix")
    vintage = source_path.stem
    h.require(date.fromisoformat(vintage).isoformat() == vintage, "Expected an ISO vintage")
    h.require(output.suffix == ".duckdb" and not output.is_symlink() and not output.parent.is_symlink()
              and not output.resolve().is_relative_to(h.HOME.resolve()), "Use a separate private DuckDB file")
    h.require(not output.exists() or output.stat().st_mode & 0o077 == 0, "Database must be private")
    initial_size = source_path.stat().st_size
    restore = h.capacity(h.HOME)["restore_bytes"]
    room(output.parent, restore)
    with closing(h.connection(source_path.absolute())) as source:
        source.execute("PRAGMA query_only=ON")
        source.execute("PRAGMA busy_timeout=500")
        high = source.execute("SELECT max(rowid) FROM responses").fetchone()[0]
        h.require(high, "No source receipts")
        create = not output.exists()
        config = {"threads": 2, "memory_limit": "1GB", "max_temp_directory_size": "512MB"}
        with duckdb.connect(str(output), read_only=verify, config=config) as db:
            if create:
                output.chmod(0o600)
                initialize(db, vintage)
                has_clean_prices = True
            else:
                has_clean_prices = check_schema(db)
            (saved,) = db.execute("SELECT * FROM checkpoint").fetchall()
            h.require(saved[:3] == (vintage, SCHEMA, SCREEN_VERSION), "Vintage or version changed, rebuild separately")
            prior = saved[3]
            h.require(type(prior) is int and prior >= 0, "Bad checkpoint")
            h.require(prior <= high, "Archive truncated")
            if not verify:
                h.require(table_checks(db) == saved[5], "Database rows changed since checkpoint. Replay before use")
                reconcile(db)
            hasher = hashlib.sha256()
            start = 0 if verify else prior
            for item in entries(source, 0, start):
                fingerprint(hasher, item)
            if not verify:
                h.require(hasher.hexdigest() == saved[4], "Previously loaded archive changed")
            resume_replay = not verify and prior > 0 and _projection_key(saved) == replay_base
            if resume_replay:
                previous_hash = hasher.copy()
            catalog = set(h.catalog(source))
            target = prior if verify else high
            if limit is not None:
                target = min(high, prior + limit)
            if verify:
                _replay_rows(db, source, 0, target, hasher, catalog)
            else:
                batch, histories, size = defaultdict(list), {}, 0
                for item in entries(source, start, target):
                    receipt, rows = checked(item, catalog)
                    fingerprint(hasher, item)
                    stage(batch, receipt, rows)
                    if receipt[2] in TABLES:
                        histories[item[0]] = rows
                    size += len(rows)
                    if size >= 100_000 or len(batch["receipts"]) >= 600 or item[0] == target:
                        growth = max(0, source_path.stat().st_size - initial_size)
                        publish(db, source, batch, histories, hasher.hexdigest(), output.parent, restore + growth)
                        batch, histories, size = defaultdict(list), {}, 0
            if resume_replay and target > prior:
                _replay_rows(db, source, prior, target, previous_hash, catalog)
            if install_clean_view and not has_clean_prices:
                db.execute(CLEAN_PRICE_VIEW)
            report = summary(db)
            (checkpoint,) = db.execute("SELECT * FROM checkpoint").fetchall()
            if verify or resume_replay:
                report["projection_key"] = _projection_key(checkpoint)
            report["replayed_responses"] = prior if verify else target-prior if resume_replay else 0
            end = source.execute("SELECT max(rowid) FROM responses").fetchone()[0]
            h.require(end is not None and end >= high, "Archive truncated during refresh")
            report.update(verified=verify or resume_replay, added=target-prior, source_at_start=high, pending_at_start=high-target,
                          source_at_finish=end, pending_at_finish=end-target, caught_up=end == target)
            return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vintage", type=date.fromisoformat)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--install-clean-view", action="store_true",
                        help="Add the cleaned price view to an explicitly selected existing projection")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--limit", type=int, help="Maximum new responses for one bounded refresh")
    mode.add_argument("--verify", action="store_true", help="Read-only replay of every loaded receipt and finding")
    mode.add_argument("--follow", action="store_true", help="Refresh on new receipts every five minutes until stopped")
    args = parser.parse_args()
    if args.install_clean_view and (args.out is None or args.verify):
        parser.error("--install-clean-view needs --out and a write refresh")
    os.umask(0o077)
    output = args.out or DEFAULT / f"world-{args.vintage}-v{SCHEMA}.duckdb"
    if not args.verify:
        output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = h.ROOT / f"{args.vintage}.sqlite"
    while True:
        report = refresh(path, output, limit=args.limit, verify=args.verify,
                         install_clean_view=args.install_clean_view)
        print(json.dumps(report, indent=2), flush=True)
        if not args.follow:
            break
        while True:
            time.sleep(300)
            with closing(h.connection(path)) as source:
                if source.execute("SELECT max(rowid) FROM responses").fetchone()[0] != report["responses"]:
                    break


if __name__ == "__main__":
    main()
