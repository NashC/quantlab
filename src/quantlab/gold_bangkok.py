"""Recover the cancelled Songkran holidays from the immutable 412638 replay.

https://www.set.or.th/en/market/news-and-alert/newsdetails?id=2020033663&symbol=S11
The recovered days require new session indices. Never splice into the old tape.
"""
from collections import Counter
from contextlib import closing
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
import sys
import zlib

import duckdb

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_reviewed import PARENT

DAYS = tuple(f"2020-04-{n}" for n in (10, 13, 14, 15, 16))
DIRECTORY = "0670106ebc74f2837ceff4789e76505b76e0f8d03f12969d3fb4deeaa1f21f18"


def valid(row):
    values = [row[k] for k in ("open", "high", "low", "close", "adjusted_close", "volume")]
    if not all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in values):
        return False
    op, high, low, close, _, _ = values
    return low <= min(op, close) <= max(op, close) <= high


def chain(bars, anchors):
    if not anchors or any(d not in bars or not valid(bars[d]) for d in DAYS):
        return []
    if tuple(bars[d][k] for d in DAYS[::4] for k in ("close", "adjusted_close", "volume")) != anchors:
        return []
    returns = []
    for left, right in zip(DAYS, DAYS[1:]):
        ratio = bars[right]["close"] / bars[left]["close"]
        adjusted = bars[right]["adjusted_close"] / bars[left]["adjusted_close"]
        if not .5 < ratio < 2 or not abs(ratio - adjusted) <= .0001:
            return []
        returns.append(ratio - 1)
    return returns


def recover(archive, panel, package, out):
    checked(panel/"directory.csv", DIRECTORY)
    files = [panel/"all_actions.parquet", *sorted(panel.glob("bars-*.parquet"))]
    manifest = "".join(f"{fingerprint(f)}  {f.name}\n" for f in files)
    if sha256(manifest.encode()).hexdigest() != "6e6add5067e6100462540e4f19433324ccd67fb6c5a52cb332f8d4445d091e8c":
        raise ValueError("Changed Bangkok bars or corporate actions")
    checked(package/"execution.json", PARENT)
    scope = json.loads((package/"execution.json").read_text())["markets"]["BK"]
    checked(package/"BK.parquet", scope["sha256"])
    i = scope["days"].index(DAYS[-1])
    if scope["days"][i-1] != DAYS[0]:
        raise ValueError("Unexpected Bangkok calendar")
    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(str(panel/"bars-*.parquet"), union_by_name=True).create_view("bars")
        db.read_parquet(str(panel/"all_actions.parquet")).create_view("actions")
        db.read_parquet(str(package/"BK.parquet")).create_view("tape")
        rows = db.execute("""
            select p.id,p.px,p.adj,p.volume,b.px,b.adj,b.volume
            from bars p join bars b on p.id=b.id and b.i=p.i+1
            join tape t on t.id=p.id and t.i=p.i and t.px=p.px
            where b.i=? and p.status=9 and b.status=3
              and not p.unmatched and not b.unmatched and not p.recovered and not b.recovered
              and not exists (select 1 from actions a where a.id=p.id and a.ex_date>? and a.ex_date<=?)
              and not exists (select 1 from tape x where x.id=b.id and x.i=b.i)
            qualify count(*) over(partition by p.id)=1
        """, [i, DAYS[0], DAYS[-1]]).fetchall()
        anchors = {r[0]: r[1:] for r in rows}
    counts = Counter(anchors=len(anchors))
    out.mkdir(mode=0o700, exist_ok=True)
    uri = archive.resolve().as_uri()+"?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db, (panel/"directory.csv").open() as f, \
            (out/"observations.csv").open("w") as g, (out/"intervals.csv").open("w") as h:
        if db.execute("select max(rowid) from responses").fetchone() != (412638,):
            raise ValueError("Wrong replay")
        prices, intervals = csv.writer(g), csv.writer(h)
        prices.writerow("id code date close adjusted_close volume sha256 complete_chain".split())
        intervals.writerow("id date economic_return".split())
        for listing in csv.DictReader(f):
            key = int(listing["id"])
            row = db.execute("select job,sha256,original_zlib from responses where rowid=?", [key]).fetchone()
            if not row and key <= 412638:
                raise ValueError("Missing receipt inside frozen replay")
            if not row:
                counts["absent"] += 1
                continue
            job, digest, blob = row
            raw = zlib.decompress(blob)
            if job != "eod BK "+listing["code"] or sha256(raw).hexdigest() != digest:
                raise ValueError("Unmatched Bangkok receipt")
            counts["receipts"] += 1
            selected = [r for r in json.loads(raw) if r["date"] in DAYS]
            bars = {r["date"]: r for r in selected}
            if len(bars) != len(selected):
                raise ValueError("Duplicate Bangkok observation")
            returns = chain(bars, anchors.get(key))
            if returns:
                counts["complete"] += 1
                intervals.writerows((key, d, v) for d, v in zip(DAYS[1:], returns, strict=True))
            for d in DAYS[1:-1]:
                if d in bars and valid(bars[d]):
                    counts[d] += 1
                    r = bars[d]
                    prices.writerow([key, listing["code"], d, r["close"], r["adjusted_close"],
                                     r["volume"], digest, bool(returns)])
    print(dict(counts))


if __name__ == "__main__":
    recover(*map(Path, sys.argv[1:]))
