"""Rebuild a private DuckDB database from audited EODHD ETF captures. Offline only."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import ExitStack
from decimal import Decimal
from pathlib import Path

import duckdb

BASE = Path.home() / "Library/Application Support/QuantLab"
HOME = Path.home() / ".quantlab"
AUDIT = Path(__file__).resolve().parents[1] / "collector/backup/audit_history.py"
FLOOR = 50 << 30
SCHEMA = {
    "captures": """snapshot VARCHAR, ticker VARCHAR, batch VARCHAR, receipt VARCHAR, captured TIMESTAMPTZ,
        volume_basis VARCHAR, check_status VARCHAR, missing_sessions INTEGER, excluded_quotes INTEGER,
        quality_json VARCHAR, research_authorized BOOLEAN, PRIMARY KEY (snapshot,ticker)""",
    "endpoints": """snapshot VARCHAR, ticker VARCHAR, kind VARCHAR, response VARCHAR, received TIMESTAMPTZ,
        requested_from DATE, requested_through DATE, original_rows INTEGER, included_rows INTEGER,
        flagged BOOLEAN, PRIMARY KEY (snapshot,ticker,kind)""",
    "prices": """snapshot VARCHAR, ticker VARCHAR, session DATE, open_price DECIMAL(38,16),
        high DECIMAL(38,16), low DECIMAL(38,16), close_price DECIMAL(38,16),
        adjusted_close DECIMAL(38,16), volume BIGINT, PRIMARY KEY (snapshot,ticker,session)""",
    "distributions": """snapshot VARCHAR, ticker VARCHAR, ex_date DATE, currency VARCHAR,
        original_amount DECIMAL(38,16), adjusted_amount DECIMAL(38,16), declared DATE, recorded DATE,
        payable DATE, PRIMARY KEY (snapshot,ticker,ex_date)""",
    "splits": """snapshot VARCHAR, ticker VARCHAR, ex_date DATE, terms VARCHAR, new_per_old VARCHAR,
        PRIMARY KEY (snapshot,ticker,ex_date)""",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def room(folder, allowance=0):
    require(shutil.disk_usage(folder).free >= FLOOR + allowance, "Stop at the 50 GiB free-space floor")


def read(folder, key):
    require(len(key) == 64 and all(c in "0123456789abcdef" for c in key), "Invalid digest")
    path = folder / key
    require(not path.is_symlink() and path.is_file(), "Missing original or unexpected link")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == key, "Archive changed")
    return json.loads(raw, parse_float=Decimal)


def number(value):
    n = Decimal(value)
    require(n.is_finite() and n > 0 and n.adjusted() < 22 and n.as_tuple().exponent >= -16,
            "Unsafe decimal conversion")
    return format(n, 'f')


def extract(history, batch, key, writers):
    objects = history / "objects"
    m = read(history / "snapshots", key)
    require(m["provider"] == "EODHD" and m["schema"] in (2, 3), "Expected a historical ETF receipt")
    source, = m["sources"]
    files = source["files"]
    receipt = read(objects, files["receipt.json"])
    panels = read(objects, m["normalized_sha256"])
    require(set(panels) == set(source["symbols"]), "Unexpected ticker set")
    for symbol, panel in panels.items():
        ref = (key, symbol + ".US")
        fund = m["funds"][symbol]
        skipped = fund["evidence"].get("excluded_zero_volume", [])
        writers["captures"].writerow((*ref, batch, files["receipt.json"], receipt["completed"],
            source["volume_basis"], fund["status"], fund["coverage"]["missing_sessions"],
            len(skipped), json.dumps(fund, default=str, sort_keys=True), False))
        for kind, name in (("eod", "bars"), ("div", "dividends"), ("splits", "splits")):
            filename = symbol + "-" + kind + ".json"
            meta = receipt["files"][filename]
            raw = read(objects, files[filename])
            records = {row["date"]: row for row in raw}
            included = panel[name]
            omitted = set(skipped) if kind == "eod" else set()
            days = {row["date"] for row in included}
            require(files[filename] == meta["sha256"] and len(records) == len(raw) == meta["rows"]
                    and len(days) == len(included) and days.isdisjoint(omitted)
                    and days | omitted == records.keys() and all(records[d]["volume"] == 0 for d in omitted),
                    "Unreconciled response")
            writers["endpoints"].writerow((*ref, kind, meta["sha256"], meta["received"], meta["first"],
                meta["through"], len(raw), len(included), filename in receipt["flags"]))
            for row in included:
                d = row["date"]
                original = records[d]
                if kind == "eod":
                    values = [number(row[k]) for k in ("open", "high", "low", "close", "adjusted_close")]
                    volume = Decimal(row["volume"])
                    require(volume > 0 and volume == int(volume), "Nonintegral volume")
                    writers["prices"].writerow((*ref, d, *values, int(volume)))
                elif kind == "div":
                    require(Decimal(row["amount"]) == original["unadjustedValue"], "Cash changed")
                    writers["distributions"].writerow((*ref, d, original["currency"], number(row["amount"]),
                        number(original["value"]), original.get("declarationDate"), original.get("recordDate"),
                        original.get("paymentDate")))
                else:
                    writers["splits"].writerow((*ref, d, original["split"], row["ratio"]))


def load_tables(db, folder):
    for table, columns in SCHEMA.items():
        db.execute(f"CREATE TABLE {table} ({columns})")
        db.execute(f"""COPY {table} FROM ? (FORMAT CSV, HEADER false, AUTO_DETECT false)""",
                   [str(folder / (table + ".csv"))])
    for table, kind in (("prices", "eod"), ("distributions", "div"), ("splits", "splits")):
        bad = db.execute(f"""
            SELECT count(*) FROM (SELECT * FROM endpoints WHERE kind=?) e FULL JOIN
            (SELECT snapshot,ticker,count(*) n FROM {table} GROUP BY ALL) f USING(snapshot,ticker)
            WHERE e.included_rows IS NULL OR e.included_rows <> coalesce(n,0)""", [kind]).fetchone()[0]
        require(not bad, "Endpoint row count mismatch")
    db.execute("""CREATE VIEW inventory AS
        SELECT c.ticker,c.snapshot,c.captured,c.batch,c.check_status,c.missing_sessions,c.excluded_quotes,
               c.research_authorized,min(session) first_session,max(session) last_session,count(*) bars
        FROM captures c JOIN prices USING(snapshot,ticker) GROUP BY ALL""")
    # Rank entire deliveries. Never combine revised prices with older actions.
    db.execute("""CREATE VIEW longest_capture AS SELECT * FROM inventory
        QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY last_session DESC, first_session ASC,
        captured DESC, snapshot)=1""")
    for table in ("prices","distributions","splits"):
        db.execute(f"""CREATE VIEW selected_{table} AS
            SELECT f.*, a.check_status, a.research_authorized FROM {table} f
            JOIN longest_capture a USING(snapshot,ticker)""")


def build(history, report, output):
    require(report["backup_integrity"] == "PASS" and report["batches"], "Backup reconciliation required")
    keys = {key: batch for batch, item in report["batches"].items() for key in item["snapshots"]}
    require(len(keys) == len(report["batches"]) and all(len(x["snapshots"]) == 1
            for x in report["batches"].values()), "Ambiguous capture")
    require(not output.exists() and not output.is_symlink(), "Choose a new database name")
    room(output.parent, 1 << 30)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        folder = Path(work)
        with ExitStack() as stack:
            writers = {k: csv.writer(stack.enter_context((folder / (k + ".csv")).open("x", newline="")))
                       for k in SCHEMA}
            for key, batch in sorted(keys.items()):
                room(folder, 1 << 30)
                extract(history, batch, key, writers)
        tmp = folder / "archive.duckdb"
        room(folder, 1 << 30)
        with duckdb.connect(str(tmp)) as db:
            load_tables(db, folder)
            db.execute("CREATE TABLE verification AS SELECT ? AS backup_audit", [json.dumps(report,sort_keys=True)])
            db.execute("CHECKPOINT")
        with duckdb.connect(str(tmp), read_only=True) as db:
            stats = {k: db.execute(f"SELECT count(*) FROM {k}").fetchone()[0] for k in
                     (*SCHEMA, "longest_capture", "selected_prices", "selected_distributions", "selected_splits")}
            require(stats["endpoints"] == report["reservations_matched"] == stats["captures"] * 3,
                    "Not all responses accounted for")
            require(db.execute("SELECT count(DISTINCT snapshot) FROM captures").fetchone()[0] == len(keys),
                    "Missing snapshot")
            stats["excluded_quotes"] = db.execute("SELECT sum(excluded_quotes) FROM captures").fetchone()[0]
        tmp.chmod(0o600)
        room(folder)
        os.link(tmp, output)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    audit = subprocess.check_output([BASE / "HistoryTools/bin/python", "-I", "-B", AUDIT])
    print(json.dumps(build(HOME / "history", json.loads(audit), args.out), indent=2))
