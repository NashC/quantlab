"""Private DuckDB worker. The research CLI supplies already replayed panel rows."""

import json
import sys
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb


def export(rows, path):
    columns = ("dataset_sha256", "symbol", "date", "close", "adjusted_close",
               "cash", "split", "total_return", "total_index")
    expected = [tuple(row[name] for name in columns) for row in rows]
    expected.sort(key=lambda row: (row[1], row[2]))
    dest = Path(path)
    config = {"autoinstall_known_extensions": "false", "autoload_known_extensions": "false"}
    with TemporaryDirectory(dir=dest.parent) as staging, duckdb.connect(config=config) as db:
        path = str(Path(staging) / "verified.parquet")
        db.execute("CREATE TABLE panel (" + ", ".join(f'"{name}" VARCHAR' for name in columns) + ")")
        if expected:
            db.executemany("INSERT INTO panel VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", expected)
        db.sql('SELECT * FROM panel ORDER BY symbol, "date"').write_parquet(path, compression="zstd")
        actual = db.read_parquet(path).order('symbol, "date"').fetchall()
        if expected != actual:
            raise ValueError("Parquet round trip failed")
        os.replace(path, dest)


if __name__ == "__main__":
    export(json.load(sys.stdin), sys.argv[1])
