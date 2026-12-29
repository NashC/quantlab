"""Reproduce the frozen grid and isolate adjusted-return selection and marking effects."""
import csv
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

from quantlab import economic_series, gld_review as study, quality_snapshot as snap
from quantlab.codec import json_bytes
from quantlab.historian import require


def load_panel(series,days,codes,data,mask,expected):
    """Use only valid economic pairs in both arms. Keep existing screening restrictions."""
    old = data["ret"]
    panel = np.full_like(old,np.nan)
    count = 0
    with duckdb.connect(":memory:",config={"threads":2}) as db:
        db.read_parquet(str(series/"series.parquet")).create_view("daily")
        cursor = db.execute("""WITH tickers AS (
           SELECT unnest(?) AS code,generate_subscripts(?,1)-1 AS j),
           dates AS (SELECT unnest(?::DATE[]) AS session,generate_subscripts(?,1)-1 AS i)
           SELECT i::INTEGER AS i,j::INTEGER AS j,reconstructed,adjusted
           FROM daily JOIN tickers USING(code) JOIN dates USING(session)
           WHERE eligible_pair""",[codes,codes,days[1:],days[1:]])
        while True:
            batch = cursor.fetch_df_chunk(64)
            if not len(batch):
                break
            ix = batch.i.to_numpy(),batch.j.to_numpy()
            count += len(batch)
            panel[ix] = batch.reconstructed.to_numpy()
            require(np.allclose(batch.adjusted.to_numpy(),data["vendor"][ix],rtol=0,atol=1e-12,
                                equal_nan=True),"Adjusted levels disagree")
    require(count==expected==np.isfinite(panel).sum(),"Missing or duplicate economic pair")
    excluded = 0
    for start in range(0,len(codes),128):
        sl = slice(start,start+128)
        legacy,new = old[:,sl],panel[:,sl]
        use = np.isfinite(legacy) & mask[sl]
        require(np.allclose(legacy[use],new[use],atol=1e-12,rtol=1e-12),"Economic history changed")
        excluded += int((np.isfinite(new) & ~np.isfinite(legacy)).sum())
        new[~np.isfinite(legacy)] = np.nan
    return panel,excluded


def reorder(ret,i,ids):
    """Score common candidates in stable ticker order ending at the previous close."""
    require(i>=253,"Incomplete warmup")
    ids = np.sort(ids)
    path = ret[i-253:i-1][:,ids]
    require(np.isfinite(path).all() and np.all(path>-1),"Invalid signal window")
    score = np.log1p(path).sum(axis=0).round(12)
    return ids[np.argsort(-score,kind="stable")]


def grid(days,codes,data,cat,events,ranks):
    c = study.c
    byvol = {v:c.study.select(days,codes,data,ranks,events,2011,v,"reset") for v in c.FLOORS}
    return dict(c.experiments(days,cat,data,byvol))


def difference(a,b,codes):
    weights = lambda t:{codes[j]:float(v[0]) for j,v in t.items()}
    x,y = weights(a),weights(b)
    # Reordering equal positions can move a floating-point budget residual.
    changed = [k for k in sorted(x.keys()|y.keys())
               if k not in x or k not in y or abs(x[k]-y[k])>1e-12]
    if not changed:
        return None
    return dict(economic_only=sorted(x.keys()-y.keys()),adjusted_only=sorted(y.keys()-x.keys()),
                weight_changes={k:[x.get(k,0.),y.get(k,0.)] for k in changed})


def write_csv(path,rows):
    with path.open("x",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run(folder,key,series,pin,out):
    snap.verify(folder,key)
    meta = economic_series.verify(series,pin)
    require(meta["snapshot"]==key,"Different release")
    replay = json.loads((folder/"replay.json").read_bytes())
    days,codes,data,cat,mask,events = study.study_inputs(folder,replay,
        json.loads((folder/"source-check.json").read_bytes()))
    require((days[0],days[-1])==(meta["first"],meta["last"]),"Wrong calendar")
    print("Loaded control inputs",flush=True)
    ranked = study.c.study.rank_panel(days,codes,data,mask,events)
    original = grid(days,codes,data,cat,events,ranked)
    controls = {}
    for y,paths in replay["results"].items():
        require(paths.keys()==original.keys(),"Different grid")
        for name,ref in paths.items():
            controls[y,name] = study.stats(days,codes,data,original[name],events,int(y),ref)
    require(len(controls)==84,"Missing control")
    print("Reproduced 84 controls",flush=True)
    data["ret"],excluded = load_panel(series,days,codes,data,mask,meta["counts"]["reconstructed"])
    economic = {i:reorder(data["ret"],i,ids) for i,ids in ranked.items()}
    require(all(np.array_equal(ranked[i],ids) for i,ids in economic.items()),"Ranking drift")
    rebuilt = grid(days,codes,data,cat,events,economic)
    require(rebuilt==original,"Changed economic orders")
    adjusted = dict(data,ret=np.where(np.isfinite(data["ret"]),data["vendor"],np.nan))
    others = {i:reorder(adjusted["ret"],i,ids) for i,ids in ranked.items()}
    alternative = grid(days,codes,adjusted,cat,events,others)
    rank_rows = []
    for i,ids in economic.items():
        moves = int(np.count_nonzero(others[i]!=ids))
        rank_rows.append(dict(signal=days[i-1],planned=days[i],candidates=len(ids),rank_changes=moves,
                         top20_swaps=len(set(ids[:20])-set(others[i][:20]))))
    changes = {name:{days[i]:d for i,t in orders.items()
                     if (d:=difference(t,alternative[name][i],codes))} for name,orders in rebuilt.items()}
    print("Reranked",len(rank_rows),"months",flush=True)
    rows = []
    for (y,name),ref in controls.items():
        def simulate(panel,orders):
            return study.stats(days,codes,panel,orders[name],events,int(y))
        base = simulate(data,rebuilt)
        require(all(abs(base[k]-ref[k])<=1e-8 for k in ref),"Control metric drift")
        selected = simulate(data,alternative)
        vendor = simulate(adjusted,alternative)
        dates = [d for d in changes[name] if d[:4]>=y]
        rows.append(dict(start=int(y),scenario=name,changed_months=len(dates),
                    changed_membership=sum(bool(changes[name][d]["economic_only"]) for d in dates),
                    selection_bp=10000*(selected["cagr"]-base["cagr"]),
                    valuation_bp=10000*(vendor["cagr"]-selected["cagr"]),
                    total_bp=10000*(vendor["cagr"]-base["cagr"]),
                    **{label+"_"+field:value for label,metrics in
                       (("control",ref),("economic",base),("adjusted_selection",selected),("adjusted",vendor))
                       for field,value in metrics.items()}))
    require(all(abs(row["selection_bp"]+row["valuation_bp"]-row["total_bp"])<1e-8
                for row in rows),"Unattributed return effect")
    write_csv(out/"runs.csv",rows)
    write_csv(out/"rankings.csv",rank_rows)
    (out/"orders.json").write_bytes(json_bytes(changes))
    snap.verify(folder,key)
    economic_series.verify(series,pin)
    summary = dict(snapshot=key,series=pin,controls=len(controls),legacy_exclusions=excluded,
               scenarios=len(changes),changed_scenarios=sum(bool(d) for d in changes.values()),
               changed_scenario_months=sum(map(len,changes.values())),
               membership_changes=sum(bool(r["economic_only"]) for d in changes.values() for r in d.values()),
               membership_months=len({dt for d in changes.values() for dt,r in d.items() if r["economic_only"]}),
               changed_runs=sum(bool(r["changed_months"]) for r in rows),
               rank_months=sum(bool(r["rank_changes"]) for r in rank_rows),
               max_control_wealth_delta=max(abs(r["control_ending_wealth"]-r["economic_ending_wealth"]) for r in rows),
               certified=False,files={p.name:snap.sha(p) for p in out.iterdir()})
    (out/"summary.json").write_bytes(json_bytes(summary))
    print(summary)


if __name__=="__main__":
    os.umask(0o077)
    release,key,series,pin,path = sys.argv[1:]
    parent = snap.destination(Path(path).parent)
    target = parent/Path(path).name
    require(not target.exists() and not target.is_symlink(),"Choose a new private path")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"report"
        stage.mkdir()
        run(Path(release).resolve(),key,Path(series),pin,stage)
        stage.rename(target)
