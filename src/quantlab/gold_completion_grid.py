"""Fixed cross-market request grid. No sorting by returns or dropping blocked legs."""
import json
import subprocess
from collections import Counter
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from quantlab.gold_lab import dispatch, checked
from quantlab.gold_reviewed import PARENT

JS = """const fs=require('fs');require('./etf_local_cost.js');require('./etf_gold.js');
const packet=JSON.parse(fs.readFileSync(0));
const legs=goldReplay(packet,5);
console.log(JSON.stringify(legs.map(l=>l.reason?null:l)));"""


def run(root):
    checked(root/"execution.json",PARENT)
    studio=SimpleNamespace(root=root,gold_folder=root)
    catalog=dispatch(studio,dict(action="gold_catalog"))
    trials=[]
    for market,choices in sorted(catalog["markets"].items()):
        for asset,currency,start,end,_ in choices:
            if not start<=2020<=end:
                continue
            plan=dict(market=market,asset=asset,currency=currency,rule="momentum_63",
                      control="volatility_63",count=3,frequency="quarterly",bp=5,unique=True,
                      members=False,estimate=False,symbols="",start=2020,end=2020)
            t=perf_counter()
            packet=dispatch(studio,dict(action="gold_replay",snapshot=PARENT,plan=plan))
            prep=perf_counter()-t
            accounts=json.loads(subprocess.check_output(["node","-e",JS],cwd=Path(__file__).resolve().parent,
                               input=json.dumps(packet,allow_nan=False).encode()))
            lengths=["blocked" if a is None else len(a["path"]) for a in accounts]
            reasons=[l.get("blocker",{}).get("kind") for l in packet["legs"]]
            if len(lengths)!=2 or any(size!=("blocked" if why else len(packet["days"]))
                                      for size,why in zip(lengths,reasons,strict=True)):
                raise ValueError("Account and eligibility disagree")
            trials.append(dict(plan=plan,seconds=perf_counter()-t,prepare=prep,
                               accounts=accounts,blockers=[l.get("blocker") for l in packet["legs"]],
                               complete=not any(reasons),reasons=reasons,sessions=len(packet["days"])))
    return dict(release=PARENT,requested=len(trials),completed=sum(t["complete"] for t in trials),
                first_failure=dict(Counter(next(r for r in t["reasons"] if r) for t in trials if not t["complete"])),
                blocked_legs=dict(Counter(r for t in trials for r in t["reasons"] if r)),trials=trials)


if __name__=="__main__":
    import sys
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))
