"""Reconstruct monthly missing sets with Python and verify the cash arithmetic independently."""
from collections import Counter,defaultdict
import json
from pathlib import Path
import sys
import duckdb

root,history,out=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_bytes())
summary=json.loads((out/"coverage.json").read_bytes())
review=json.loads((out/"reconciliation.json").read_bytes())
total=Counter()
matched=only=0
with duckdb.connect(config={"threads":2}) as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("signals")
    for market,scope in meta["markets"].items():
        days=scope["days"]
        index={d:i for i,d in reversed(list(enumerate(days)))}
        month={d[:7]:k for d,k in index.items()}
        starts=sorted(month[m] for m in month if m>="2011-01")
        ends=dict(zip(starts,starts[1:]+[len(days)-1],strict=True))
        signals=db.execute("""select id,k,vintage from signals where market=? and isin_lines=1
                            and cash_flag='' and length(isin)=12""",[market]).fetchall()
        tape=defaultdict(set)
        for k,ids in db.read_parquet(str(root/(market+".parquet"))).aggregate("id,list(i)").fetchall():
            tape[k].update(ids)
        gaps=set()
        paths={}
        hits=Counter()
        for key,k,v in signals:
            stop=ends[k]
            missing=set(range(k,stop+1))-tape[key]
            reason="complete"
            for i in sorted(missing,reverse=True):
                reason=("entry" if i==k else "ended" if i>scope["last"].get(str(key),i)
                        else "boundary" if i==stop else "holding")
                gaps.add((key,k,i,reason))
            paths[key,k]=(reason,len(missing))
            hits[reason]+=1
        saved=db.read_parquet(str(out/f"{market}-paths.parquet")).project("id,k,result,gaps").fetchall()
        assert len(saved)==len(signals)==len(paths)
        assert {(key,k):(r,n) for key,k,r,n in saved}==paths
        assert set(db.read_parquet(str(out/f"{market}-gaps.parquet")).fetchall())==gaps
        assert hits==summary["markets"][market]["primary"]
        total.update(hits)
        db.read_parquet(str(out/f"{market}-review.parquet")).create_view("review",replace=True)
        cash={(key,i) for key,i in db.sql("select id,i from review where cause='cash arithmetic matched'").fetchall()}
        candidates=Counter((key,k) for key,k,i,r in gaps if r=="holding" and (key,i) in cash)
        n=sum(count==paths[p][1] for p,count in candidates.items())
        assert n==review["markets"][market]["cash_only_paths"]
        only+=n
        matched+=sum(candidates.values())
        if not cash:
            continue
        folder=history/f"breadth-v{signals[0][2]}"
        if market!="US":
            folder/=market
        db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("bars",replace=True)
        db.read_parquet(str(folder/"actions.parquet")).create_view("events",replace=True)
        values=db.sql("""select r.id,r.i,p.px,b.px,p.adj,b.adj,b.ret,e.amount,e.ex_date
          from review r join bars b using(id,i) join events e using(id,i)
          join bars p on p.id=r.id and p.i=r.i-1
          where r.cause='cash arithmetic matched' and e.kind='cash' and e.events=1 and not e.wrong_unit""").fetchall()
        assert len(values)==len(cash)
        for key,i,prior,close,a,b,ret,amount,day in values:
            assert day.isoformat() in (days[i],days[i]+"T00:00:00") and i-1 in tape[key] and i not in tape[key]
            assert 0<amount<prior and abs((close-prior+amount)/prior-ret)<1e-10
            assert abs(b*(prior-amount)-a*close)<=0.0001*a*(prior-amount)
assert total==summary["primary"] and matched==review["monthly_held"]["cash arithmetic matched"]
print(total,matched,only)
