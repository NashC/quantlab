"""Matched research sensitivity to isolated, reversible gross-return hypotheses."""
from contextlib import nullcontext
from pathlib import Path
import sys
import numpy as np
import pandas as pd

from quantlab import scale_ledger
from quantlab.canonical_backtest import (BENCHMARKS,BOOK,INPUTS,PRIOR,c,grid,json_bytes,ledger,
    load_panel,publish,require,snap)
from quantlab.tier_replay import STUDY,VERIFIED,load_peers,audit_targets
from quantlab.tier_audit import verify_paths

LEDGER="207d47b00b4640f48978d07d291f0e23eb5781dcdc6d08622478eb58b6e2f5f8"
LABELS=("control","tvix","epv","zsl","combined")


def run(base,folder,root,*,basis=False):
    require(folder.name==STUDY,"Different comparison study")
    entries=scale_ledger.read(base/"scale-ledger-v1",LEDGER)
    ref,days,cat,codes,data,flags,_,events,mask,prior,book=load_panel(base,folder)
    labels=LABELS
    if basis:
        from quantlab import basis_replay as br
        labels=br.LABELS
        updates=br.load(base,days,codes,flags)
    rows,monthly=[],[]
    before={k:data[k][:,[codes.index(s) for s in ("TVIX","EPV","ZSL")]].copy() for k in data}
    with ledger.checkout(data,days,codes,book):
        for label in labels:
            chosen=[r for r in entries if label in ("combined","liquidity","discount_hold") or label==r["code"].lower()]
            marks=br.prices(data,codes,updates) if label in ("liquidity","discount_hold") else nullcontext()
            with scale_ledger.checkout(data,days,codes,chosen), marks:
                ranked=c.study.rank_panel(days,codes,data,mask,events)
                if label=="control":
                    peers=load_peers(base,days,ranked)
                if label=="discount_hold":
                    ranked=br.restrict(flags,ranked)
                require(len(ranked)==180,"Wrong signals")
                byvol={v:c.study.select(days,codes,data,ranked,events,2011,v,"reset") for v in c.FLOORS}
                targets,_=c.portfolios(days,cat,data,byvol,duplicate_bp=3,peers=peers)
                audit_targets(root,label,targets,days,codes,peers)
                if label=="control":
                    original=targets
                arm=label+"_3"
                for year,group in ref["results"].items():
                    for name in group:
                        y=int(year)
                        metrics,growth=grid.stats(days,codes,data,targets[name],events,y,None)
                        old=prior[3,y,name]
                        if label=="control" or name in BENCHMARKS:
                            require(all(np.isclose(v,float(old[k]),atol=1e-9,rtol=1e-11)
                                        for k,v in metrics.items()),"Control drift")
                        changed=sum(days[i][:4]>=year and (set(t)!=set(original[name][i]) or
                            any(abs(v[0]-original[name][i][j][0])>1e-12 for j,v in t.items()))
                            for i,t in targets[name].items())
                        rows.append(dict(arm=arm,start=y,scenario=name,changed_months=changed,
                            delta_cagr_bp=10000*(metrics["cagr"]-float(old["cagr"])),**metrics))
                        monthly.extend((arm,y,name,n,float(v)) for n,v in enumerate(growth,1))
                active=[r for r in rows if r["arm"]==arm and r["scenario"] not in BENCHMARKS]
                print(arm,grid.describe(active),np.median([r["delta_cagr_bp"] for r in active]),flush=True)
    for k,x in before.items():
        require(x.tobytes()==data[k][:,[codes.index(s) for s in ("TVIX","EPV","ZSL")]].tobytes(),
                "Rollback failed "+k)
    pd.DataFrame(rows).to_csv(root/"runs.csv",index=False)
    pd.DataFrame(monthly,columns=["arm","start","scenario","period","growth"]).to_csv(root/"monthly.csv",index=False)
    (root/"blocked.json").write_bytes(json_bytes([]))
    runs,months,blocked=verify_paths(root,base/"corrected-grid",labels)
    if basis:
        br.compare(base,root,runs)
    report=dict(ledger=LEDGER,inputs=INPUTS,prior=PRIOR,snapshot=STUDY,peers=VERIFIED,
        documented=BOOK,paths=len(runs),months=months,blocked=blocked,restored=True,applied=0,certified=False,
        files={p.name:snap.sha(p) for p in root.iterdir()})
    if basis:
        report.update(basis=br.BASIS,scale_run=br.SCALE_RUN)
    (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,study,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,study.resolve(),root))
