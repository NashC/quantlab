"""Check the 2020 grid using full sorted signal tables and direct strict-bar lookups."""
import json
from pathlib import Path
import sys

import duckdb

root,report=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_text())
trials=json.loads(report.read_text())["trials"]
expected={(market,a,c) for market,scope in meta["markets"].items()
          for a,c,y,z,_ in scope["choices"] if y<=2020<=z}
assert len(expected)==len(trials)
with duckdb.connect(config={"threads":2}) as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("g")
    for t in trials:
        p=t["plan"]
        market=p["market"]
        expected.remove((market,p["asset"],p["currency"]))
        scope=meta["markets"][market]
        days=scope["days"]
        starts=[i for i,d in enumerate(days) if d[:4]=="2020" and d[5:7] in ("01","04","07","10")
                and days[i-1][:7]!=d[:7]]
        assert len(starts)==4
        db.read_parquet(str(root/(market+".parquet"))).create_view("t",replace=True)
        for pos,sort in enumerate(["momentum_63 desc","volatility_63 asc"]):
            ranks=db.execute(f"""select k,id from g where market=? and asset_class=? and currency=?
                and cash_flag='' and isin_lines=1 and k in (select unnest(?))
                order by k,{sort},id""",[market,p["asset"],p["currency"],starts]).fetchall()
            picks={i:[key for k,key in ranks if i==k][:3] for i in starts}
            keys=sorted({key for ids in picks.values() for key in ids})
            prices=set(db.execute("""select id,i from t where id in (select unnest(?)) and i>=?""",
                                  [keys,starts[0]]).fetchall()) if keys else set()
            failure=None
            for start,stop in zip(starts,starts[1:]+[len(days)-1]):
                held=sorted(picks[start])
                if len(held)!=3:
                    failure='coverage'
                    break
                missing=next(((i,key) for i in range(start,stop+1) for key in held if (key,i) not in prices),None)
                if missing:
                    i,key=missing
                    last=scope["last"].get(str(key))
                    failure='execution' if i==start else 'exit' if last is not None and last<i else 'mark'
                    break
            assert t["reasons"][pos]==failure,(market,p["asset"],pos,failure,t["reasons"])
        assert t["complete"]==all(r is None for r in t["reasons"])
assert not expected
print(len(trials),"requests and",2*len(trials),"leg statuses matched")
