"""Rebuild regional rankings and completion flags without the portfolio engine."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

import duckdb

root, reports, events = map(Path,sys.argv[1:])
meta = json.loads((root/"execution.json").read_bytes())
with duckdb.connect(config={"threads":2}) as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("g")
    global_counts = Counter(db.sql("select isin,strftime(fill,'%Y-%m') from g").fetchall())
    for market in ("SW","LSE"):
        report = json.loads((reports/f"{market}-reviewed.json").read_bytes())
        days = meta["markets"][market]["days"]
        dates = {day:i for i,day in enumerate(days)}
        with events.open() as f:
            cash = {(int(r["id"]), dates[r["ex_date"]]):r["status"] for r in csv.DictReader(f)
                    if r["market"]==market and r["status"] in ("issuer","archive")}
        fixes = {(key,i):v for key,i,v in report["reconstructed"]}
        db.read_parquet(str(root/f"{market}.parquet")).create_view("prices",replace=True)
        traded = set(db.sql("select id,i from prices").fetchall())
        for key,i in fixes:
            assert (key,i) not in traded and (key,i-1) in traded and (key,i+1) in traded
        rows = db.execute("""select id,isin,asset_class,currency,k,momentum_63,volatility_63,cash_flag
                          from g where market=?""",[market]).fetchall()
        local = Counter((r[1],r[3],r[4]) for r in rows)
        for mode in ("global","local"):
            groups = defaultdict(list)
            for key,isin,asset,unit,k,mom,vol,flag in rows:
                n = local[isin,unit,k] if mode=="local" else global_counts[isin,days[k][:7]]
                if not flag and len(isin or "")==12 and n==1:
                    groups[asset,unit,k].append((key,mom,vol))
            stats = report[mode]["stats"]
            assert sum(map(len,groups.values()))==stats["months"]
            assert len({x[0] for group in groups.values() for x in group})==stats["listings"]
            for row in report[mode]["runs"]:
                p = row["plan"]
                ks = [dates[d] for d in sorted(row["eligible"])]
                end = max(i for d,i in dates.items() if int(d[:4])==p["start"])
                for j in (0,1):
                    possible = dict.fromkeys(row["scenarios"],True)
                    for k,stop in zip(ks,ks[1:]+[end],strict=True):
                        group = groups[p["asset"],p["currency"],k]
                        assert len(group)==row["eligible"][days[k]]
                        if len(group)<3:
                            possible = dict.fromkeys(possible,False)
                            continue
                        for key,_,_ in sorted(group,key=lambda x:(x[2] if j else -x[1],x[0]))[:3]:
                            for i in range(k,stop+1):
                                if (key,i) in traded:
                                    continue
                                for label in possible:
                                    allowed = (label=="price_test" and (key,i) in fixes
                                               or label in ("archive","price_test") and (key,i) in cash
                                               or label=="issuer" and cash.get((key,i))=="issuer")
                                    possible[label] &= k<i<stop and allowed
                    for label,ok in possible.items():
                        assert ok == (row["scenarios"][label]["accounts"][j] is not None)
        print(market,report["changes"],len(fixes))
