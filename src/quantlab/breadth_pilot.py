"""Offline variable-size comparisons. Preserve exact membership, fills and exits."""
from collections import Counter, defaultdict
import json
from math import isfinite
from pathlib import Path
import sys

import duckdb

from quantlab.gold_endpoint_accounts import rebalance
from quantlab.gold_lab import checked, schedule
from quantlab.gold_silver import PARENT, international, international_counts, international_inputs
from quantlab.historian import require
from quantlab.market_intervals import COVERAGE
from quantlab.world_blockers import GRID


def replay(baskets, end, bars, cash, bp):
    """Equal dollars after net trading costs. Never shrink after seeing a price."""
    require(isfinite(bp) and 0 <= bp <= 100, "Invalid costs")
    held = {}
    value = 1.
    fees = turnover = 0.
    path = []
    starts = list(baskets)
    require(starts and starts == sorted(starts) and end > starts[-1], "Invalid periods")
    for a, b in zip(starts, starts[1:]+[end], strict=True):
        ids = baskets[a]
        if not ids:
            return {"block": "empty"}
        if any(a not in bars[k] for k in ids):
            return {"block": "entry"}
        target, volume, cost = rebalance(held, value, ids, bp/10000)
        if held:
            turnover += volume/value/2
        fees += cost
        held = dict.fromkeys(ids, target)
        for i in range(a+1, b+1):
            for k in ids:
                if i in bars[k]:
                    require((k,i) not in cash, "Overlapping mark")
                    rate = bars[k][i]
                elif i < b and (k, i) in cash:
                    rate = cash[k, i]
                else:
                    return {"block": "missing"}
                require(type(rate) in (int, float) and isfinite(rate) and rate > -1, "Invalid return")
                held[k] *= 1+rate
        value = sum(held.values())
        require(isfinite(value) and value > 0, "Invalid NAV")
        path.append([a, b, ids, value, cost])
    return dict(nav=value, fees=fees, turnover=turnover, path=path)


def run(root, wide, output):
    for path, digest in [(root/"execution.json", PARENT), (wide/"coverage77.json", COVERAGE),
                         (wide/"world74.json", GRID)]:
        checked(path, digest)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet", meta["signals"])
    grid = json.loads((wide/"world74.json").read_bytes())["rows"]
    report = json.loads((wide/"coverage77.json").read_bytes())
    supported = international_counts(international_inputs(wide, PARENT)[0])
    counts = Counter()
    results = []
    exits = defaultdict(set)
    shortages = defaultdict(set)
    priority = []
    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("g")
        for m, section in report["markets"].items():
            scope = meta["markets"][m]
            days = scope["days"]
            checked(root/f"{m}.parquet", scope["sha256"])
            db.read_parquet(str(root/f"{m}.parquet")).create_view("t", replace=True)
            marks = international(wide, PARENT, m, days)[0] if m in supported else {}
            ranks = defaultdict(list)
            for asset, currency, i, key, mom, vol, lag, fill in db.execute(
                    """select asset_class,currency,k,id,momentum_63,volatility_63,signal,fill
                    from g where market=? and cash_flag='' and isin_lines=1""", [m]).fetchall():
                require(i > 0 and isfinite(mom) and isfinite(vol) and str(lag) == days[i-1] and str(fill) == days[i], "Signal lag")
                ranks[asset, currency, i].append((-mom, vol, key))
            bars = defaultdict(dict)
            for key, i, ret, px in db.sql("select id,i,ret,px from t").fetchall():
                require(i not in bars[key] and isfinite(px) and px > 0 and (key,i) not in marks,
                        "Bad tape")
                bars[key][i] = ret
            for rec in section["records"]:
                idx = rec["index"]
                p = grid[idx]["plan"]
                require(p["market"] == m and p["unique"] and not p["estimate"], "Scope")
                reasons = set()
                for leg in rec["legs"]:
                    for reason, key, i in leg:
                        reasons.add(reason)
                        if reason == "ended":
                            last = scope["last"][str(key)]
                            require(i > last, "Premature exit")
                            exits[m, key, days[last]].add(idx)
                if "underfilled" not in reasons:
                    continue
                fills, end = schedule(days, p)
                pool = {i: ranks[p["asset"], p["currency"], i] for i in fills}
                for i, names in pool.items():
                    if len(names) < p["count"]:
                        shortages[m, p["asset"], p["currency"], days[i], len(names)].add(idx)
                deficit = sum(max(0, p["count"]-len(names)) for names in pool.values())
                if reasons == {"underfilled"} and deficit == 1:
                    at = next(i for i in fills if len(pool[i]) < p["count"])
                    priority.append([idx, m, p["asset"], p["currency"], days[at], p["count"]])
                if not all(pool.values()):
                    counts["empty"] += 1
                    continue
                accounts = []
                for side in (0, 1):
                    baskets = {i: sorted(x[2] for x in sorted(names,
                               key=lambda x: (x[side], x[2]))[:p["count"]])
                               for i, names in pool.items()}
                    accounts.append(replay(baskets, end, bars, marks, p["bp"]))
                ok = all("block" not in a for a in accounts)
                require(ok == (reasons == {"underfilled"}), "Coverage mismatch")
                if ok:
                    same = all(a[2] == b[2] for a,b in zip(*(x["path"] for x in accounts),strict=True))
                    results.append(dict(index=idx, plan=p, identical=same, legs=accounts))
                    counts["identical" if same else "different"] += 1
                else:
                    counts["blocked"] += 1
    require(sum(counts.values()) == 1767, "Unexpected pilot cohort")
    def queue(items):
        return [[*k, sorted(v)] for k,v in sorted(items.items())]
    with output.open("x") as stream:
        json.dump(dict(source=COVERAGE, one_short=priority, counts=counts, comparisons=results,
                       unresolved_exits=queue(exits), shortages=queue(shortages), promotions=0),
                  stream, allow_nan=False, sort_keys=True)
    print(counts, len(exits), len(shortages))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
