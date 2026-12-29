"""Retrospective sensitivity to four suspected missing reverse splits. No source edits."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from quantlab import economic_replay as replay, gld_review as study, quality_snapshot as snap
from quantlab.codec import json_bytes
from quantlab.historian import require


CASES = (("ZSL","2010-04-15",10), ("ZSL","2011-02-25",4),
         ("EPV","2011-02-25",4), ("ZSL","2012-05-11",5))


def apply_case(data,i,j,divisor):
    require(i>0 and not data["event"][i-1,j],"Existing event or invalid index")
    ratio = data["close"][i,j]/data["close"][i-1,j]
    require(abs(ratio/divisor-1)<.15 and
            all(abs(1+data[k][i-1,j]-ratio)<=.0001 for k in ("ret","discount","vendor")),
            "Recheck observed move")
    data["event"][i-1,j] = True
    for k in ("ret","discount","vendor"):
        data[k][i-1,j] = (1+data[k][i-1,j])/divisor-1
    return dict(observed=ratio-1,hypothetical=ratio/divisor-1)


def run(folder,key,root):
    snap.verify(folder,key)
    baseline = json.loads((folder/"replay.json").read_bytes())
    days,codes,data,cat,mask,events = study.study_inputs(folder,baseline,
        json.loads((folder/"source-check.json").read_bytes()))
    original = study.grid(days,codes,data,cat,mask,events)
    control = {}
    for y,paths in baseline["results"].items():
        require(paths.keys()==original.keys(),"Different grid")
        for name,ref in paths.items():
            control[y,name] = study.stats(days,codes,data,original[name],events,int(y),ref)
    require(len(control)==84,"Incomplete baseline")
    print("Verified 84 controls",flush=True)
    shocks = [dict(code=c,session=d,divisor=k,**apply_case(data,days.index(d),codes.index(c),k))
              for c,d,k in CASES]
    revised = study.grid(days,codes,data,cat,mask,events)
    changes = {n:{days[i]:diff for i,t in orders.items()
               if (diff:=replay.difference(t,revised[n][i],codes))} for n,orders in original.items()}
    rows = []
    for (y,n),base in control.items():
        fixed = study.stats(days,codes,data,original[n],events,int(y))
        alt = study.stats(days,codes,data,revised[n],events,int(y))
        count = sum(d[:4]>=y for d in changes[n])
        require(y=="2011" or (not count and alt==base==fixed),"Out-of-window drift")
        rows.append(dict(start=int(y),scenario=n,changed_months=count,
            fixed_orders_bp=10000*(fixed["cagr"]-base["cagr"]),
            reranking_bp=10000*(alt["cagr"]-fixed["cagr"]),
            total_bp=10000*(alt["cagr"]-base["cagr"]),
            **{k+"_"+field:v for k,s in (("base",base),("fixed",fixed),("hypothesis",alt))
               for field,v in s.items()}))
    replay.write_csv(root/"runs.csv",rows)
    (root/"changes.json").write_bytes(json_bytes(changes))
    snap.verify(folder,key)
    result = dict(snapshot=key,controls=len(control),cases=shocks,hypothetical=True,certified=False,
        changed_runs=sum(bool(r["changed_months"]) for r in rows),
        changed_months=sum(map(len,changes.values())),files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result)


if __name__=="__main__":
    os.umask(0o077)
    release,key,path = sys.argv[1:]
    parent = snap.destination(Path(path).parent)
    target = parent/Path(path).name
    require(not target.exists() and not target.is_symlink(),"Choose a fresh output path")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"study"
        stage.mkdir()
        run(Path(release).resolve(),key,stage)
        stage.rename(target)
