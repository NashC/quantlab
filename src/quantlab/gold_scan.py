"""Scan fixed discovery trials without ranking their returns."""
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, fingerprint, leg, schedule


def matched(path, snapshot):
    groups = defaultdict(set)
    with path.open() as f:
        for row in csv.DictReader(f):
            if row["snapshot"]!=snapshot:
                raise ValueError("Readiness scan uses a different snapshot")
            if row["status"]=="complete":
                key = tuple(row[k] for k in ("market","asset","currency","year","frequency"))
                groups[key].add(row["rule"])
    return [(*key,sorted(rules)) for key,rules in sorted(groups.items()) if len(rules)>=2]


def scan(root, out):
    meta = json.loads((root/"execution.json").read_text())
    stamp = fingerprint(root/"execution.json")
    checked(root/"gold.parquet", meta["signals"])
    out.mkdir(exist_ok=True, mode=0o700)
    with duckdb.connect(config={"threads":2}) as db, (out/"trials.csv").open("w") as file:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        writer = csv.writer(file)
        writer.writerow("market asset currency year frequency rule min_eligible status code day id cash_scenario snapshot".split())
        for market, scope in meta["markets"].items():
            path = root/(market+".parquet")
            checked(path, scope["sha256"])
            db.read_parquet(str(path)).create_view("tape",replace=True)
            days = scope["days"]
            for asset,currency,start,end,_ in scope["choices"]:
                group = defaultdict(list)
                for k,key,code,mom,vol in db.execute("""select k,id,code,momentum_63,volatility_63
                    from gold where market=? and asset_class=? and currency=? and cash_flag=''""",
                    [market,asset,currency]).fetchall():
                    group[k].append((key,code,mom,vol))
                for year in range(start,end+1):
                    p = dict(start=year,end=year,count=3,frequency="monthly",estimate=False)
                    months,stop = schedule(days,p)
                    chosen = {}
                    for rule,metric,sign in (("momentum_63",2,-1),("reversal_63",2,1),("volatility_63",3,1)):
                        chosen[rule] = {k:sorted([(r[0],r[1],len(group[k])) for r in
                            sorted(group[k],key=lambda r:(sign*r[metric],r[0]))[:3]]) for k in months}
                    ids = {item[0] for selections in chosen.values() for names in selections.values() for item in names}
                    bars = defaultdict(dict)
                    if ids:
                        for key,i,r,px in db.execute("""select id,i,ret,px from tape where i between ? and ?
                                and id in (select unnest(?))""",[months[0],stop,sorted(ids)]).fetchall():
                            bars[key][i] = (r,px)
                    for frequency in ("monthly","quarterly"):
                        p["frequency"] = frequency
                        fills,stop = schedule(days,p)
                        for rule,selected in chosen.items():
                            result = leg(selected,rule,p,scope,fills,stop,bars,{})
                            bad = result.get("blocker",{})
                            alternate = ""
                            if bad.get("kind")=="exit" and market=="US" and asset=="Common Stock":
                                alt = leg(selected,rule,dict(p,estimate=True),scope,fills,stop,bars,meta["estimates"])
                                alternate = alt.get("blocker",{}).get("kind","complete")
                            writer.writerow([market,asset,currency,year,frequency,rule,min(len(group[k]) for k in fills),
                                             bad.get("kind","complete"),bad.get("code"),bad.get("day"),bad.get("id"),
                                             alternate,stamp])
            file.flush()


if __name__=="__main__":
    scan(*map(Path,sys.argv[1:]))
