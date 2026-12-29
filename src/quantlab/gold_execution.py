"""Build local execution inputs for the frozen Gold signal release."""
import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
from shutil import copyfile

import duckdb
import exchange_calendars as xc

from quantlab.gold_universe import CAL
from quantlab.gold_rebuild import accepted, events


def fingerprint(path):
    h = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def cash_terms(root):
    # Estimates, never evidence of actual payment timing. No stock or mixed consideration.
    path = root / "breadth-v4/STOCK_PAYMENT_EVENTS.csv"
    terms = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            if (r["status"] != "estimated" or r["review"] or r["successor"] or
                    float(r["units"]) != 0 or not r["source"] or not r["effective"]):
                continue
            key = r["id"]
            cash, price = float(r["cash"]), float(r["prior_close"])
            if key in terms or not all(math.isfinite(x) and x > 0 for x in (cash, price)):
                raise ValueError("Ambiguous cash terms")
            if r["last_trade"] <= r["effective"] <= "2020-12-31":
                terms[key] = dict(code=r["code"], last=r["last_trade"], effective=r["effective"],
                                  cash=cash, price=price, source=r["source"])
    # Earlier research has separate reviewed cash terms. Require a matching
    # issuer, one cash leg, and the final raw price before admitting a scenario.
    with (root / "breadth-v2/terminal.csv").open() as f:
        for r in csv.DictReader(f):
            if (r["status"]!="cash_terms" or r["large_change"]!="False" or
                    not r["panel_cik"] or r["panel_cik"]!=r["cik"] or not r["source"] or
                    r["first"] or r["second"] or float(r["units"]) or float(r["other"]) or
                    not r["last_trade"] <= r["day"] <= "2020-12-31"):
                continue
            cash,price=float(r["cash"]),float(r["prior_close"])
            if r["id"] in terms or not all(math.isfinite(x) and x>0 for x in (cash,price)):
                raise ValueError("Conflicting historical cash terms")
            terms[r["id"]]=dict(code=r["code"], last=r["last_trade"], effective=r["day"],
                                cash=cash, price=price, source=r["source"])
    return terms


def build(root, snapshot, out):
    meta = json.loads((snapshot/"manifest.json").read_text())
    if meta["version"] != 1 or not meta["scope"].startswith("Worker 3 47c295a,"):
        raise ValueError("Expected the frozen Gold release")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    source = out / "gold.parquet"
    copyfile(snapshot/"gold.parquet", source)
    key = fingerprint(source)
    if key != meta["sha256"]["gold.parquet"]:
        raise ValueError("Gold signals changed")
    result = dict(version=1, signals=key, markets={}, estimates=cash_terms(root))
    with duckdb.connect(config={"threads": 2, "memory_limit": "1500MB"}) as db:
        db.read_parquet(str(source)).create_view("gold")
        for market, version in db.sql("select distinct market,vintage from gold order by market").fetchall():
            if market not in CAL or market in result["markets"] or not isinstance(version, int):
                raise ValueError("Invalid market release")
            folder = root / f"breadth-v{version}"
            if market != "US":
                folder /= market
            sessions = xc.get_calendar(CAL[market], start="2009-12-01", end="2020-12-31").sessions
            days = sessions.strftime("%Y-%m-%d").tolist()
            db.execute("create or replace temp table scope as select * from gold where market=?", [market])
            for k, signal, fill in db.sql("select distinct k,signal,fill from scope").fetchall():
                if not 252 <= k < len(days) or [str(signal), str(fill)] != days[k-1:k+1]:
                    raise ValueError("Signal calendar mismatch")
            db.read_parquet(str(folder/"bars-*.parquet"), union_by_name=True).create_view("bars", replace=True)
            # Keep the full discovery path after a name leaves the signal universe.
            # Only exact unrecovered traded marks can support fills and held returns.
            target = out / (market+".parquet")
            action_file = folder / "all_actions.parquet"
            actions = events(db, action_file if action_file.exists() else folder/"actions.parquet", days)
            db.execute("create or replace temp table verified(id bigint,i integer,px double,ret double)")
            for part in sorted(folder.glob("bars-*.parquet")):
                frame = db.read_parquet(str(part)).order("id,i").df()
                if frame.empty:
                    continue
                db.register("checked_bars", frame.loc[accepted(frame, actions)])
                db.execute("""insert into verified select id,i,px,ret
                             from checked_bars semi join scope using(id)""")
            db.sql("from verified order by id,i").write_parquet(
                str(target), compression="zstd", row_group_size=16384)
            db.read_parquet(str(target)).create_view("marks", replace=True)
            if db.execute("""select count(*)-count(distinct (id,i)),min(i),max(i)
                             from marks""").fetchone()[0] or db.execute(
                    "select count(*) from marks where i<0 or i>=?", [len(days)]).fetchone()[0]:
                raise ValueError("Invalid market observations")
            if db.sql("""select count(*) from scope s anti join marks m
                         on s.id=m.id and m.i=s.k-1 and s.px=m.px""").fetchone()[0]:
                raise ValueError("Signal prices do not match daily prices")
            # A last raw observation is diagnostic only. Never use it to rank or exclude.
            last = db.sql("""select id,max(i) from bars semi join scope using(id)
                             where px>0 and isfinite(px) and volume>0 group by id""").fetchall()
            choices = db.sql("""select asset_class,currency,min(year(fill)),max(year(fill)),count(*)
                                from scope group by all order by all""").fetchall()
            result["markets"][market] = dict(days=days, last=dict(last), choices=choices,
                                             sha256=fingerprint(target))
            print(market, target.stat().st_size, flush=True)
    (out/"execution.json").write_text(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("history", "snapshot", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    build(args.history, args.snapshot, args.out)
