"""Rebuild variable-count accounts using Lab ranking and JavaScript trading."""
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import subprocess
import sys

import duckdb

from quantlab.gold_lab import checked, leg, schedule, targets
from quantlab.gold_silver import PARENT, international, international_counts, international_inputs

root, wide, report = map(Path, sys.argv[1:])
checked(root/"execution.json", PARENT)
meta = json.loads((root/"execution.json").read_bytes())
checked(root/"gold.parquet", meta["signals"])
supported = international_counts(international_inputs(wide, PARENT)[0])
groups = defaultdict(list)
for row in json.loads(report.read_bytes())["comparisons"]:
    groups[row["plan"]["market"]].append(row)

script = """require('./src/quantlab/etf_local_cost.js');require('./src/quantlab/etf_gold.js');
const jobs=JSON.parse(require('fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(jobs.map(([packet,bp])=>goldReplay(packet,bp))));"""
total = 0
with duckdb.connect(config={"threads": 2}) as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("gold")
    for m, rows in groups.items():
        scope = meta["markets"][m]
        days = scope["days"]
        checked(root/f"{m}.parquet", scope["sha256"])
        tape = defaultdict(dict)
        for key,i,r,px in db.read_parquet(str(root/f"{m}.parquet")).select("id,i,ret,px").fetchall():
            tape[key][i] = (r,px)
        marks = international(wide,PARENT,m,days)[0] if m in supported else {}
        jobs = []
        for row in rows:
            p = dict(row["plan"], tier="silver")
            fills,end = schedule(days,p)
            selected = targets(db,p,days,fills)
            legs = []
            for metric, reference in zip((p["rule"],p["control"]), row["legs"], strict=True):
                names = selected[metric]
                for i,period in zip(fills,reference["path"],strict=True):
                    assert i == period[0] and [x[0] for x in names[i]] == period[2]
                    assert len(names[i]) == min(names[i][0][2], p["count"])
                # Only the allocation step uses equal weights on the pre-ranked names.
                account = leg(names,"equal",p,scope,fills,end,tape,{},mark_returns=marks)
                assert "reason" not in account
                legs.append(account)
            jobs.append([dict(days=days[fills[0]:end+1],legs=legs),p["bp"]])
        actual = json.loads(subprocess.check_output(["node","-e",script],input=json.dumps(jobs).encode()))
        for row, (packet,_), pair in zip(rows,jobs,actual,strict=True):
            dates = packet["days"]
            years = (date.fromisoformat(dates[-1])-date.fromisoformat(dates[0])).days/365.25
            for js,ref in zip(pair,row["legs"],strict=True):
                assert abs(js["nav"]-ref["nav"]) < 1e-9
                assert abs(js["fees"]-ref["fees"]) < 1e-9
                assert abs(js["turnover"]*years-ref["turnover"]) < 1e-9
                total += 1
assert total == 774
print("Matched Lab accounts",total)
