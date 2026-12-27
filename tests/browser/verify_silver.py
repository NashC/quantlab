"""Paired frozen Lab verification. Run with execution-v2 and the market-wide directory."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from itertools import product
import json
import sys
from types import SimpleNamespace
from time import perf_counter

import duckdb
from quantlab.gold_lab import dispatch

root,wide=map(Path,sys.argv[1:])
studio=SimpleNamespace(root=root,gold_folder=root,silver_folder=wide)
catalog=dispatch(studio,dict(action="gold_catalog"))
results=Counter()
elapsed=[]
with duckdb.connect() as db:
    db.read_parquet(str(wide.parent.parent/"cash-reconciliation/sensitivity.parquet")).create_view("saved")
    for market in ("TO","US"):
        for asset,currency,first,last,_ in catalog["markets"][market]:
            for year in range(max(2011,first),min(2020,last)+1):
                for frequency,count in product(('monthly','quarterly'),(1,3,5,10)):
                    p=dict(market=market,asset=asset,currency=currency,start=year,end=year,
                           frequency=frequency,bp=5,count=count,symbols="",members=False,unique=True,
                           estimate=False,rule="momentum_63",control="volatility_63")
                    def run(plan):
                        return dispatch(studio,dict(action="gold_replay",snapshot=catalog["snapshot"],plan=plan))
                    gold=run(p)
                    start=perf_counter()
                    silver=run(dict(p,tier="silver"))
                    elapsed.append(perf_counter()-start)
                    assert gold["days"]==silver["days"] and silver["silverRelease"]==catalog["silverRelease"]
                    assert [leg.get("reason") for leg in gold["legs"]]==silver["strictReasons"]
                    for strict,trial in zip(gold["legs"],silver["legs"],strict=True):
                        if not strict.get("reason"):
                            assert trial==dict(strict,distributions=[])
                        if trial.get("reason"):
                            continue
                        for e in trial["distributions"]:
                            (prev,px,cash,ref),=db.execute("""select prior_px,px,amount,receipt
                                from saved where market=? and id=? and ex_date=?""",
                                [market,e["id"],e["day"]]).fetchall()
                            expected=(D(str(px))+D(str(cash)))/D(str(prev))-1
                            assert ref==e["receipt"] and e["day"] not in trial["orders"]
                            idx=gold["days"].index(e["day"])
                            assert idx<len(gold["days"])-1
                            assert abs(D(str(trial["values"][str(e["id"])][idx]))-expected)<D("1e-10")
                    results["blocked" if any("reason" in l for l in silver["legs"])
                            else "added" if any(silver["strictReasons"]) else "unchanged"]+=1
print(results)
assert results=={"unchanged":70,"added":31,"blocked":227}
print(results,"Silver server seconds, first / median / p95",elapsed[0],sorted(elapsed)[164],sorted(elapsed)[311])
