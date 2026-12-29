"""Matched comparison of correction versions crossed with the duplicate-exposure policy."""
from collections import Counter
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

from quantlab import correction_ledger as ledger, economic_replay, gld_review as study
from quantlab import quality_snapshot as snap
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def stats(days,codes,data,orders,events,year,ref):
    result,log=study.c.simulate(days,codes,data,orders,events,year)
    require(ref is None or ref==result,"Control mismatch")
    values=np.array([10000]+[r[1] for r in log[1:]]+[result["ending_wealth"]])
    monthly=values[1:]/values[:-1]-1
    require(len(monthly)==12*(2026-year),"Wrong month count")
    counts=Counter(e[2] for e in result["exceptions"])
    return dict(wealth=result["ending_wealth"],cagr=result["cagr"],drawdown=result["rebalance_drawdown"],
                cost=result["cost"],turnover=result["turnover"],vol=float(monthly.std(ddof=1)*np.sqrt(12)),
                sharpe=float(monthly.mean()/monthly.std(ddof=1)*np.sqrt(12)),gaps=counts["interior_gap"],
                unfilled=counts["unfilled_cash"],delays=len(result["delays"])),monthly


def describe(rows):
    x=np.array([r["delta_cagr_bp"] for r in rows])
    return dict(runs=len(rows),order_changes=sum(r["changed_months"]>0 for r in rows),
                over_10bp=int((abs(x)>10).sum()),min_bp=float(x.min()),max_bp=float(x.max()),
                median_absolute_bp=float(np.median(abs(x))))


def run(folder,key,book,pin,root):
    snap.verify(folder,key)
    replay=json.loads((folder/"replay.json").read_bytes())
    days,codes,data,cat,mask,events=study.study_inputs(folder,replay,
        json.loads((folder/"source-check.json").read_bytes()),allow_unrelated_append=True)
    require(cat[codes.index("UPRO")]["isin"]=="US74347X8645","Different UPRO identity")
    print("Verified release inputs",flush=True)
    paths=[(int(y),n,ref) for y,group in replay["results"].items() for n,ref in group.items()]
    require(len(paths)==84,"Wrong grid size")
    records,monthly,controls,changes,summaries=[],[],{},{},{}
    for version in (0,1,2):
        patch=ledger.read(book,pin,version,key)
        cells=[(k,days.index(r["session"])-1,codes.index(r["code"])) for r in patch
               for k in ("ret","discount","vendor","event")]
        before=[data[k][i,j].tobytes() for k,i,j in cells]
        with ledger.checkout(data,days,codes,patch,hypotheses=(version==2)):
            c=study.c
            ranks=c.study.rank_panel(days,codes,data,mask,events)
            byvol={m:c.study.select(days,codes,data,ranks,events,2011,m,"reset") for m in c.FLOORS}
            for bp in (None,3):
                label=f"v{version}_"+("legacy" if bp is None else "screen")
                grid,audit=c.portfolios(days,cat,data,byvol,duplicate_bp=bp)
                require(len(grid)==28,"Different scenario count")
                if label=="v0_legacy":
                    original=grid
                diffs={n:{days[i]:entry for i,t in orders.items()
                       if (entry:=economic_replay.difference(original[n][i],t,codes))}
                       for n,orders in grid.items()}
                changes[label]=dict(screen=audit,orders=diffs)
                batch=[]
                for year,n,ref in paths:
                    metrics,returns=stats(days,codes,data,grid[n],events,year,ref if label=="v0_legacy" else None)
                    if label=="v0_legacy":
                        controls[year,n]=metrics
                    base=controls[year,n]
                    num=sum(int(day[:4])>=year for day in diffs[n])
                    row=dict(version=version,duplicate_bp=bp or 0,start=year,scenario=n,
                        changed_months=num,**metrics,
                        **{"delta_"+k:metrics[k]-base[k] for k in metrics})
                    row["delta_cagr_bp"]=10000*row["delta_cagr"]
                    batch.append(row)
                    monthly.extend(dict(arm=label,start=year,scenario=n,period=k+1,growth=float(r))
                                   for k,r in enumerate(returns))
                summaries[label]=dict(**describe(batch),scenario_months=sum(map(len,diffs.values())),
                     by_start={y:describe([r for r in batch if r["start"]==y]) for y in (2011,2016,2021)})
                records.extend(batch)
                print(label,describe(batch),flush=True)
        require(before==[data[k][i,j].tobytes() for k,i,j in cells],"Rollback failed")
    require(len(controls)==84 and len(records)==504,"Incomplete comparison")
    snap.verify(folder,key)
    economic_replay.write_csv(root/"runs.csv",records)
    economic_replay.write_csv(root/"monthly.csv",monthly)
    (root/"changes.json").write_bytes(json_bytes(changes))
    report=dict(snapshot=key,ledger=pin,controls=84,rollbacks_verified=True,certified=False,
                summaries=summaries,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(report))
    print(digest(json_bytes(report)))


if __name__=="__main__":
    os.umask(0o077)
    release,key,book,pin,path=sys.argv[1:]
    parent=snap.destination(Path(path).parent)
    target=parent/Path(path).name
    require(not target.exists() and not target.is_symlink(),"Use a fresh path")
    with TemporaryDirectory(dir=parent) as tmp:
        stage=Path(tmp)/"study"
        stage.mkdir()
        run(Path(release).resolve(),key,Path(book),pin,stage)
        stage.rename(target)
