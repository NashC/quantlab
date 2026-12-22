"""Build and query a private, checkpoint-bound US product catalog."""
import argparse
import ctypes
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import duckdb

from quantlab import archive_matrix, world_clean_dataset as clean, world_quality
from quantlab import world_trade_dates as dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.explore_variants import _folder
from quantlab.historian import require


def _directory(db, report):
    require(report["report_version"] == world_quality.VERSION and
            report["research_authorized"] is False, "Unsupported quality report")
    checkpoint = dates.verified_checkpoint(db, report)
    lineage, _ = world_quality.receipt_lineage(db, through=checkpoint["responses"])
    require(lineage == report["checkpoint"]["receipt_lineage_sha256"], "Different receipt history")
    checkpoint["receipt_lineage_sha256"] = lineage
    rows = world_quality.rows(db, """
        WITH directory AS (
          SELECT *, count(*) OVER (PARTITION BY code) AS identities
          FROM listings WHERE market='US' AND addressable
        )
        SELECT d.code, d.name, d.venue, d.isin, d.currency, d.population, d.identities,
               d.id AS receipt, d.ordinal, r.sha256 AS receipt_hash, r.received
        FROM directory d JOIN receipts r ON d.id=r.id
        WHERE d.asset_class='ETF' ORDER BY d.code,d.id,d.ordinal
    """, [])
    require(rows and len(rows) == db.execute("""
        SELECT count(*) FROM listings WHERE market='US' AND addressable AND asset_class='ETF'
    """).fetchone()[0], "Incomplete directory evidence")
    return checkpoint, rows


@contextmanager
def verified_snapshot(database, quality):
    # Clone onto the temporary APFS volume, releasing the writer before verification.
    with TemporaryDirectory(prefix="catalog-") as tmp:
        copy = Path(tmp)/"view.duckdb"
        with duckdb.connect(str(database), read_only=True, config=clean.CONFIG):
            require(not Path(str(database)+".wal").exists(), "Wait for the archive writer")
            clone = getattr(ctypes.CDLL(None), "clonefile", None)
            require(clone and clone(os.fsencode(database), os.fsencode(copy), 0) == 0,
                    "Use an APFS volume for the archive and temporary clone")
        report = world_quality.read_snapshot(quality)["report"]
        with duckdb.connect(str(copy), read_only=True, config=clean.CONFIG) as db:
            yield db, _directory(db, report)


def source(database, quality):
    with verified_snapshot(database, quality) as (_, directory):
        return directory


SCHEMA = 1
FIELDS = ("code", "name", "venue", "isin", "currency", "population", "identities",
          "receipt", "ordinal", "receipt_hash", "received", "product", "asset", "direction",
          "leverage", "strategy", "objective", "review", "evidence")
POLICIES = {
    "qualified": (),
    "screen_notes": ("etn",),
    "screen_geared": ("etn", "amplified", "inverse"),
    "screen_specialty": ("etn", "amplified", "inverse", "volatility", "commodity", "crypto"),
    "screen_equity": ("etn", "amplified", "inverse", "equity_signal"),
    "reviewed_equity": ("reviewed_equity",),
}


def _metadata(checkpoint):
    from quantlab import instrument_rules
    return dict(schema=SCHEMA, version=instrument_rules.VERSION, checkpoint=checkpoint,
                rules_sha256=digest(Path(instrument_rules.__file__).read_bytes()),
                review_date="2026-12-22", historical_mandates_verified=False,
                research_authorized=False)


def build(folder, checkpoint, listings):
    """Immutable SQLite snapshot, referenced by the SHA-256 of its exact bytes."""
    from quantlab.instrument_rules import classify
    folder = _folder(Path(folder), create=True)
    meta = _metadata(checkpoint)
    rows = []
    for listing in sorted(listings, key=lambda x: (x["code"], x["receipt"], x["ordinal"])):
        record = dict(listing, **classify(listing))
        record["evidence"] = json_bytes(record["evidence"]).decode().strip()
        rows.append(tuple(record[k] for k in FIELDS))
    require(rows, "Empty directory")
    with TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)/"catalog.sqlite"
        path.touch(mode=0o600)
        db = sqlite3.connect(path)
        try:
            with db:
                db.execute("CREATE TABLE metadata (manifest TEXT NOT NULL)")
                db.execute("INSERT INTO metadata VALUES (?)", (json_bytes(meta).decode(),))
                db.execute("""CREATE TABLE instruments (
                    code TEXT NOT NULL, name TEXT, venue TEXT, isin TEXT, currency TEXT,
                    population TEXT NOT NULL, identities INTEGER NOT NULL, receipt INTEGER NOT NULL,
                    ordinal INTEGER NOT NULL, receipt_hash TEXT NOT NULL, received TEXT NOT NULL,
                    product TEXT, asset TEXT, direction TEXT, leverage TEXT, strategy TEXT,
                    objective REAL, review TEXT, evidence TEXT, PRIMARY KEY(receipt,ordinal))""")
                db.execute("CREATE INDEX by_code ON instruments(code)")
                db.executemany("INSERT INTO instruments VALUES ("+",".join("?" for _ in FIELDS)+")", rows)
        finally:
            db.close()
        key = digest(path.read_bytes())
        dest = folder/(key+".sqlite")
        try:
            os.link(path, dest)
        except FileExistsError:
            _read(folder, key)
    return key


def _read(folder, key):
    from quantlab.explore_inputs import _read as private_bytes
    from quantlab.explore_variants import _HASH
    require(type(key) is str and _HASH.fullmatch(key), "Invalid catalog ID")
    raw = private_bytes(_folder(Path(folder))/(key+".sqlite"), 128 << 20)
    require(digest(raw) == key, "Catalog checksum mismatch")
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        (saved,) = db.execute("SELECT manifest FROM metadata").fetchall()
        meta = json.loads(saved[0])
        require(meta == _metadata(meta["checkpoint"]), "Stale catalog rules or schema")
        rows = [dict(r) for r in db.execute("SELECT * FROM instruments ORDER BY code,receipt,ordinal")]
        require(rows, "Empty catalog")
        return meta, rows
    finally:
        db.close()


def _reasons(row, filters):
    reasons = []
    if row["identities"] != 1:
        reasons.append("ambiguous_identity")
    if row["review"] in ("identity_mismatch", "reorganization_review"):
        reasons.append(row["review"])
    for flag in filters:
        if flag == "reviewed_equity":
            if not (row["review"] == "issuer_review" and row["product"] == "etf" and
                    row["asset"] == "equity" and row["direction"] == "long" and
                    row["leverage"] == "unit" and row["strategy"] == "index_tracking"):
                reasons.append("requires_reviewed_long_unit_equity_etf")
        elif flag == "equity_signal" and row["asset"] != "equity":
            reasons.append("no_equity_signal")
        elif flag == "amplified" and row["leverage"] in ("amplified", "amplified_signal"):
            reasons.append(flag)
        elif flag in (row["asset"], row["direction"], row["product"]):
            reasons.append(flag)
    return reasons


def _select(meta, rows, packet, policy):
    require(policy in POLICIES, "Unknown catalog policy")
    require(packet["source"] == dict(checkpoint=meta["checkpoint"], pin=None) and
            packet["research_authorized"] is False, "Use a matrix from this exact checkpoint")
    by_code = {r["code"]: r for r in rows}
    require(len(by_code) == len(rows) and
            set(by_code) == {r["code"] for r in packet["instruments"]},
            "Catalog and qualification directories differ or repeat a ticker")
    excluded, selected = {}, []
    for code in packet["symbols"]:
        reasons = [] if policy == "qualified" else _reasons(by_code[code], POLICIES[policy])
        if reasons:
            excluded[code] = reasons
        else:
            selected.append(code)
    unknowns = {field: sum(by_code[s][field] == "unknown" for s in selected)
                for field in ("asset", "leverage", "direction", "strategy")}
    return dict(symbols=selected, exclusions=excluded, qualified=len(packet["symbols"]),
                unknowns=unknowns, issuer_reviewed=sum(by_code[s]["review"] == "issuer_review" for s in selected),
                policy=policy, screen_only=policy.startswith("screen_"),
                research_authorized=False, historical_mandates_verified=False)


def select(folder, key, matrices, matrix, policy):
    """Return ordered symbols suitable for the existing archive plan, never add an ineligible fund."""
    meta, rows = _read(folder, key)
    packet, _ = archive_matrix._load(_folder(Path(matrices)), matrix)
    report = dict(_select(meta, rows, packet, policy), matrix=matrix, catalog=key, version=meta["version"])
    return dict(report, selection_sha256=digest(json_bytes(report)))


def summary(folder, key):
    from collections import Counter
    meta, rows = _read(folder, key)
    counts = {field: dict(Counter(r[field] for r in rows))
              for field in ("population", "product", "asset", "strategy", "direction", "leverage", "review")}
    return dict(catalog=key, **meta, listings=len(rows), counts=counts)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=DEFAULT_ROOT/"instrument-catalogs")
    cmd = cli.add_subparsers(dest="action", required=True)
    create = cmd.add_parser("build")
    create.add_argument("--database", type=Path, default=dates.DEFAULT_DATABASE)
    create.add_argument("--quality", type=Path, default=dates.DEFAULT_QUALITY)
    query = cmd.add_parser("select")
    query.add_argument("catalog")
    query.add_argument("matrix")
    query.add_argument("policy", choices=POLICIES)
    query.add_argument("--matrices", type=Path, default=DEFAULT_ROOT/"archive-matrices")
    info = cmd.add_parser("summary")
    info.add_argument("catalog")
    args = cli.parse_args()
    if args.action == "select":
        result = select(args.folder, args.catalog, args.matrices, args.matrix, args.policy)
    else:
        key = (build(args.folder, *source(args.database, args.quality))
               if args.action == "build" else args.catalog)
        result = summary(args.folder, key)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
