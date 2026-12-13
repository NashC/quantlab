"""Private DuckDB worker. The research CLI supplies already replayed panel rows."""

import json
import sys

import duckdb


def export(rows, path):
    columns = ("dataset_sha256", "symbol", "date", "close", "adjusted_close",
               "cash", "split", "total_return", "total_index")
    expected = [tuple(row[name] for name in columns) for row in rows]
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE TABLE panel (" + ", ".join(f'"{name}" VARCHAR' for name in columns) + ")")
        db.executemany("INSERT INTO panel VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", expected)
        db.sql('SELECT * FROM panel ORDER BY symbol, "date"').write_parquet(path, compression="zstd")
        actual = db.read_parquet(path).order('symbol, "date"').fetchall()
        if expected != actual:
            raise ValueError("Parquet round trip failed")


if __name__ == "__main__":
    export(json.load(sys.stdin), sys.argv[1])
