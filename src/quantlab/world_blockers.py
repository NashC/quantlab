"""Discovery-only paired coverage diagnostics. No price substitutions or trading waivers."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
import json
import sys

import duckdb

from quantlab.gold_lab import checked,fingerprint,schedule
from quantlab.gold_silver import international,international_counts,international_inputs,PARENT,WORLD_RELEASE
from quantlab.historian import require

GRID="081bc2319e5e9533aef23f8d0f5abd14ab9f4eb154516127f723bf31f233bdaf"
PROTECTED={"underfilled","entry","boundary","ended"}


def diagnose(p,scope,ranks,traded,cash,reasons):
    fills,end=schedule(scope["days"],p)
    legs=[]
    for rule in range(2):
        missing=set()
        for a,b in zip(fills,fills[1:]+[end],strict=True):
            names=sorted(ranks.get((p["asset"],p["currency"],a),()),
                         key=lambda row:(row[rule],row[2]))[:p["count"]]
            require(len({k for _,_,k in names})==len(names),"Repeated holding")
            if len(names)<p["count"]:
                missing.add(("underfilled",0,a))
            for _,_,k in names:
                last=scope["last"][str(k)]
                for i in set(range(a,b+1))-traded.get(k,set()):
                    if i==a:
                        why="entry"
                    elif i>last:
                        why="ended"
                    elif i==b:
                        why="boundary"
                    elif (k,i) in cash:
                        continue
                    else:
                        why=reasons.get((k,i),"absent")
                    missing.add((why,k,i))
        legs.append(missing)
    return legs


def summarize(records):
    counts=Counter()
    causes=Counter()
    ceilings=Counter()
    bundles=Counter()
    for row in records:
        counts[row["status"]]+=1
        if row["status"]=="blocked":
            reasons={x[0] for leg in row["legs"] for x in leg}
            require(reasons,"Missing failure reason")
            counts["protected" if reasons&PROTECTED else "interior"]+=1
            causes.update(reasons)
            if not reasons&PROTECTED:
                bundles[" + ".join(sorted(reasons))]+=1
                if len(reasons)==1:
                    ceilings.update(reasons)
            if row["local_complete"]:
                counts["gained"]+=1
        elif not row["local_complete"]:
            counts["lost"]+=1
    return dict(counts=dict(counts),overlap=dict(causes.most_common()),
                isolated=dict(ceilings.most_common()),bundles=dict(bundles.most_common()))


def run(root,wide,history,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    checked(wide/"world74.json",GRID)
    grid=json.loads((wide/"world74.json").read_bytes())
    require(grid["source"]==PARENT and grid["release"]==WORLD_RELEASE,"Unexpected grid")
    support=international_counts(international_inputs(wide,PARENT)[0])
    report={}
    all_rows=[]
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        # This diagnostic consumes only the frozen international bars, never action files.
        folders={m:history/f"breadth-v{v}"/m for m,v in db.sql(
            "select distinct market,vintage from gold where market not in ('US','TO')").fetchall()}
        hashes={str(f.relative_to(history)):fingerprint(f) for folder in folders.values()
                for f in folder.glob("bars-*.parquet")}
        require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==
                "ec516d3ae9d5736b3be9b4bf77ff28339242f69c1aee6125a0de23beddd5d261",
                "Frozen venue bars changed")
        # Count simultaneous lines across the entire archive before narrowing the venue.
        conflicts=db.sql("""with dated as (
              select market,isin_lines,
                count(distinct (market,id)) over(partition by isin,date_trunc('month',fill)) n,
                count(distinct isin) over(partition by market,currency,code,date_trunc('month',fill)) c
              from gold)
            select count(*) from dated where market not in ('US','TO')
              and (n is distinct from isin_lines or c<>1)""").fetchone()[0]
        require(not conflicts,"Conflicting dated listing evidence")
        for m in sorted(folders):
            scope=meta["markets"][m]
            checked(root/f"{m}.parquet",scope["sha256"])
            db.read_parquet(str(root/f"{m}.parquet")).create_view("t",replace=True)
            db.read_parquet(str(folders[m]/"bars-*.parquet"),union_by_name=True).create_view("b",replace=True)
            require(not db.sql("select 1 from t anti join b using(id,i,px) limit 1").fetchall(),
                    "Strict price missing from frozen bars")
            require(not db.sql("select id,i from t group by id,i having count(*)>1 limit 1").fetchall(),
                    "Duplicate strict mark")
            require(not db.sql("select 1 from t where px is null or ret is null or not isfinite(px) or not isfinite(ret) or px<=0 or ret<=-1 limit 1").fetchall(),
                    "Invalid strict mark")
            reasons={(k,i):w for k,i,w in db.sql("""select id,i,case when count(*)>1 then 'duplicate'
                when bool_or(recovered) then 'recovered'
                when min(volume)<=0 or min(status)=2 then 'volume sequence'
                when min(status)=3 then 'absent'
                when min(status)=10 then 'cash'
                else 'status '||coalesce(min(status)::varchar,'unknown') end
                from b anti join t using(id,i) group by id,i""").fetchall()}
            traded=defaultdict(set)
            for k,i in db.sql("select id,i from t where isfinite(px) and px>0 and isfinite(ret) and ret>-1").fetchall():
                traded[k].add(i)
            cash=international(wide,PARENT,m,scope["days"])[0] if m in support else {}
            global_book,local_book=defaultdict(list),defaultdict(list)
            ids=Counter()
            rows=db.execute("""select asset_class,currency,k,id,momentum_63,volatility_63,
                isin_lines,cash_flag,length(trim(coalesce(isin,''))),
                count(distinct id) over(partition by isin,currency,date_trunc('month',fill)),
                count(distinct isin) over(partition by id,date_trunc('month',fill))
                from gold where market=?""",[m]).fetchall()
            for asset,unit,i,k,mom,vol,n,flag,size,lines,identities in rows:
                if size!=12 or identities!=1:
                    ids["identity"]+=1
                    continue
                if flag!="":
                    continue
                key=asset,unit,i
                rank=-mom,vol,k
                if n==1:
                    global_book[key].append(rank)
                if lines==1:
                    local_book[key].append(rank)
                    if n>1:
                        ids["local_only"]+=1
                else:
                    ids["ambiguous"]+=1
            records=[]
            for idx,row in enumerate(grid["rows"]):
                p=row["plan"]
                if p["market"]!=m:
                    continue
                legs=diagnose(p,scope,global_book,traded,cash,reasons)
                require([not leg for leg in legs]==row["trial"],"Blocker mismatch")
                expected="blocked" if any(legs) else "strict" if all(row["strict"]) else "added"
                require(expected==row["status"],"Pair status mismatch")
                local=diagnose(p,scope,local_book,traded,cash,reasons)
                records.append(dict(index=idx,status=row["status"],legs=[sorted(x) for x in legs],
                                    local_complete=not any(local)))
            all_rows.extend(records)
            report[m]=dict(**summarize(records),identity=dict(ids),records=records)
    summary=summarize(all_rows)
    require(len(all_rows)==3624 and summary["counts"]["blocked"]==3112,"Grid changed")
    print(summary["counts"],summary["isolated"])
    print(sorted(summary["bundles"].items(),key=lambda x:-x[1])[:8])
    with out.open("x") as f:
        json.dump(dict(source=GRID,summary=summary,markets=report,promotions=0),f,sort_keys=True)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))


def dashboard(folder):
    """Return only aggregate coverage, never individual position or trade records."""
    path=folder/"coverage77.json"
    if not path.is_file():
        return None
    raw=path.read_bytes()
    require(sha256(raw).hexdigest()=="768bb5b8662f480225abc1e8c30aa816fbeae2f7d0c2542b7950002e744fe339","Blocker report changed")
    packet=json.loads(raw)
    require(packet["source"]==GRID and packet["promotions"]==0,"Wrong coverage source")
    venues=[]
    queue=[]
    for m,market in sorted(packet["markets"].items()):
        counts=market["counts"]
        strict,added,blocked,inside=(counts.get(k,0) for k in ("strict","added","blocked","interior"))
        require(strict+added+blocked==len(market["records"]) and
                blocked==inside+counts.get("protected",0),"Coverage mismatch")
        venues.append([m,len(market["records"]),strict,strict+added,blocked,inside,
                       counts.get("gained",0),counts.get("lost",0)])
        grouped=defaultdict(list)
        for row in market["records"]:
            gaps={tuple(x) for leg in row["legs"] for x in leg}
            causes={x[0] for x in gaps}
            if causes and not causes&PROTECTED:
                grouped[" + ".join(sorted(causes))].append(gaps)
        for reason,groups in grouped.items():
            queue.append([m,reason,len(groups),len(set.union(*groups))])
    queue.sort(key=lambda x:(-x[2],x[3],x[0],x[1]))
    require(sum(x[2] for x in queue)==sum(x[5] for x in venues),"Repair queue mismatch")
    return dict(venues=venues,queue=queue,counts=packet["summary"]["counts"])
