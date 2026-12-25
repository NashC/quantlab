"""Parallel calendar and rolling eligibility scenarios. Never replace the Gold release."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import csv
import json
from itertools import chain, groupby
from math import isfinite, prod, isclose
from pathlib import Path
from statistics import stdev
import sys

import duckdb

from quantlab.gold_calendar_screen import panel
from quantlab.gold_exchange_days import CLOSED, OPEN
from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_requalify import PANEL_FILES, bridge
from quantlab.gold_reviewed import PARENT

UNITS = {"BK": "THB", "PSE": "PHP", "RO": "RON"}


PANELS = {
    "BK": "9b5056b76384e69c5d2a7776e95152129fe1581719955728a1154f91e869e3af",
    "PSE": "c7e4cb7fbed2f30b59ceb36d8476f697004f4a9e5fe5f9bea1498abe183536b6",
    "RO": "fb7945e6c937d1d0f2751f2fa4fea805b7cfdc2ea62fb231ae573c5f66075c8c",
}


def verify_panel(root, market):
    files = [root/"directory.csv", root/"all_actions.parquet", *sorted(root.glob("bars-*.parquet"))]
    manifest = "".join(f"{fingerprint(f)}  {f.name}\n" for f in files)
    if sha256(manifest.encode()).hexdigest() != PANELS[market]:
        raise ValueError("Changed market directory, bars or actions")


def calendar(days, market):
    if not days or days != sorted(set(days)) or days[-1] > "2020-12-31":
        raise ValueError("Invalid discovery sessions")
    additions = {d for d in OPEN.get(market, set()) if days[0] <= d <= days[-1]}
    return sorted((set(days) - CLOSED[market]) | additions)


def recovered(folder):
    checked(folder/"observations.csv", "96d224452d5d8ec4a3dd6bba68709a01c1634eb68d2addabca9fadc1224c9b51")
    checked(folder/"intervals.csv", "649eb85cc86e0d91c99343e5c67f34df5c40542ee45b4463ce6f1f3e6524203e")
    with (folder/"intervals.csv").open() as f:
        returns = {(int(r["id"]), r["date"]): float(r["economic_return"]) for r in csv.DictReader(f)}
    with (folder/"observations.csv").open() as f:
        prices = {(int(r["id"]), r["date"]): float(r["close"]) for r in csv.DictReader(f)}
    return prices, returns


def observations(bars, actions, days, original, extra):
    prices, returns = extra
    raw, clean = {}, {}
    sessions = set(days)
    conflict = min((d for d in bars if d not in sessions), default="9999")
    index = {d: i for i, d in enumerate(original)}
    for i, day in enumerate(days):
        if day >= conflict:
            break
        if day in prices:
            raw[i] = prices[day]
        if day in returns:
            if day not in prices:
                raw[i] = bars[day][0]
            clean[i] = returns[day]
            continue
        row = bars.get(day)
        if not row:
            continue
        px, adj, volume, status, recovered_bar, unmatched, value = row
        raw[i] = px
        if i:
            previous = days[i-1]
            if previous not in index:
                continue
            if index[day] != index[previous]+1:
                if any(previous < d <= day for d in actions):
                    continue
                value = bridge(bars.get(previous), row)
                if value is not None:
                    clean[i] = value
                continue
        if (status == 9 and recovered_bar is False and unmatched is False and value is not None
                and isfinite(value) and value > -1 and all(
                    x and isfinite(x) and x > 0 for x in (px, adj, volume, px*volume))):
            clean[i] = value
    return raw, clean


def signals(days, data, names, holds):
    recent, results = {}, {}
    for j, day in enumerate(days):
        if j < 252 or days[j-1][:7] == day[:7]:
            continue
        paths = defaultdict(list)
        for key, (raw, _) in data.items():
            if j-1 not in raw:
                continue
            path = tuple(raw.get(i) for i in range(j-63, j))
            if None not in path and min(path) > 0 and len(set(path)) >= 10:
                paths[path].append(key)
        for ids in paths.values():
            if len(ids) > 1:
                recent.update(dict.fromkeys(ids, j))
        if day < "2011-01-01":
            continue
        for key, name in names.items():
            if key not in data or j-recent.get(key, -999) < 252 or (name, day[:7]) in holds:
                continue
            clean = data[key][1]
            if not all(x in clean for x in range(j-1, j-253, -1)):
                continue
            window = [clean[i] for i in range(j-63, j)]
            results[day, key] = (prod(1+x for x in window)-1, stdev(window)*252**.5)
    return results


def market_run(market, history, package, folder, out, meta, replay=None):
    base = meta["markets"][market]["days"]
    revised = calendar(base, market)
    root = panel(history, market)
    verify_panel(root, market)
    with (root/"directory.csv").open() as stream:
        listings = list(csv.DictReader(stream))
    names = {int(r["id"]): r["code"] for r in listings if r["identity_status"] == "directory_only"
             and r["isin"] and r["currency"] == UNITS[market]}
    with (history/"breadth-v28/CASH_WINDOW_REVIEW.csv").open() as stream:
        holds = {(r["code"], r["fill"][:7]) for r in csv.DictReader(stream) if r["market"] == market}
    extras = defaultdict(lambda: ({}, {}))
    if market == "BK":
        for n, field in enumerate(recovered(folder)):
            for (key, day), value in field.items():
                extras[key][n][day] = value
    data = [{}, {}]
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        ref = {(str(day), key): (mom, vol) for day, key, mom, vol in db.execute(
            "select fill,id,momentum_63,volatility_63 from gold where market=? and cash_flag=''",
            [market]).fetchall()}
        actions = defaultdict(set)
        for key, d in db.read_parquet(str(root/"all_actions.parquet")).project("id,ex_date::date").fetchall():
            actions[key].add(str(d))
        db.read_parquet(str(root/"bars-*.parquet"), union_by_name=True).create_view("bars")
        cursor = db.execute("""select id,i,px,adj,volume,status,recovered,unmatched,ret
                               from bars order by id,i""")
        batches = iter(lambda: cursor.fetchmany(8192), [])
        for key, rows in groupby(chain.from_iterable(batches), lambda r: r[0]):
            bars = {}
            for _, i, *bar in rows:
                if not 0 <= i < len(base) or base[i] in bars:
                    raise ValueError("Duplicate or invalid market bar")
                bars[base[i]] = bar
            data[0][key] = observations(bars, actions[key], base, base, ({}, {}))
            data[1][key] = observations(bars, actions[key], revised, base, extras[key])
    before, after = [signals(days, series, names, holds)
                     for days, series in zip((base, revised), data, strict=True)]
    discrepancies = set(before) ^ set(ref)
    discrepancies.update(k for k in before.keys() & ref.keys()
                         if any(not isclose(x, y, rel_tol=1e-10, abs_tol=1e-12)
                                for x, y in zip(before[k], ref[k], strict=True)))
    # Never certify a raw fill past a closure conflict or broken corrected chain.
    revised_index = {day: i for i, day in enumerate(revised)}
    fill_index = {day: i for i, day in enumerate(base)}
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet(str(root/"bars-*.parquet"), union_by_name=True).create_view("bars")
        db.execute("create table candidates(id bigint, i int)")
        pairs = [(key, fill_index[day]) for day, key in after
                 if day in fill_index and revised_index[day] in data[1][key][1]]
        if pairs:
            db.executemany("insert into candidates values (?,?)", pairs)
        strict = {(base[i], key) for key, i in db.sql("""
            select id,i from bars semi join candidates using(id,i)
            where status=9 and not recovered and not unmatched and isfinite(ret) and ret > -1
            and px>0 and adj>0 and volume>0 and isfinite(px*volume) and isfinite(adj)
        """).fetchall()}
    if replay is not None:
        if discrepancies:
            raise ValueError("Unreconciled baseline cannot be replayed")
        replay(market, listings, base, revised, data, before, after, root, out)
    with (out/f"{market}-signals.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow("fill id code baseline_mismatch original corrected momentum_63 volatility_63 strict_fill_observed".split())
        for k in sorted(set(before) | set(after) | set(ref)):
            w.writerow([*k, names.get(k[1], ""), k in discrepancies, k in before, k in after,
                        *after.get(k, ("", "")), k in strict])
    (out/f"{market}-days.txt").write_text("\n".join(revised)+"\n")
    return dict(market=market, directory=len(listings), with_bars=len(data[0]),
                removed_days=sorted(set(base)-set(revised)), added_days=sorted(set(revised)-set(base)),
                baseline=len(before), mismatches=len(discrepancies), corrected=len(after),
                gained=len(after.keys()-before.keys()), lost=len(before.keys()-after.keys()),
                gained_with_strict_fill=len((after.keys()-before.keys()) & strict),
                gained_listings=len({key for _, key in after.keys()-before.keys()}),
                status="investigate" if discrepancies else "experimental")


def build(history, package, folder, out, *, replay=None):
    checked(package/"execution.json", PARENT)
    meta = json.loads((package/"execution.json").read_text())
    checked(package/"gold.parquet", meta["signals"])
    checked(history/"breadth-v28/CASH_WINDOW_REVIEW.csv", PANEL_FILES["../CASH_WINDOW_REVIEW.csv"])
    out.mkdir(mode=0o700, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = list(pool.map(lambda m: market_run(m, history, package, folder, out, meta, replay), UNITS))
    (out/"report.json").write_text(json.dumps(reports, indent=2))
    print(reports)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
