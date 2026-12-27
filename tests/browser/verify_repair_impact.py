"""Independent impact cross-check using frozen calendars and previous gap exports."""
from collections import defaultdict,Counter
from pathlib import Path
import json,sys
import duckdb

root,wide=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_bytes())["markets"]
report=json.loads((wide/"impact-reviewed.json").read_bytes())
db=duckdb.connect()
gold=db.read_parquet(str(root/"gold.parquet")).create_view("gold")
db.read_csv(str(wide.parent/"bulk-reviewed/events.csv"),header=True).create_view("events")
all_days=Counter()
size=Counter()
for m in ("US","TO","KO","KQ"):
    for kind in ("review","gaps"):
        db.read_parquet(str(wide.parent/"checked"/f"{m}-{kind}.parquet")).create_view(kind,replace=True)
    if m in ("US","TO"):
        n,a,b=db.execute("""with paths as (
          select g.id,g.k,bool_and(role='holding' and cause in ('cash review','cash arithmetic matched')) ok,
          bool_and(coalesce(status in ('archive','issuer'),false)) supported,
          bool_and(coalesce(status='issuer',false)) confirmed
          from gaps g join review using(id,i) left join events e on e.market=? and e.id=g.id and e.ex_date=review.day
          group by g.id,g.k)
          select count(*),countif(supported),countif(confirmed) from paths where ok""",[m]).fetchone()
        assert n==report["blockers"][m]["cash"] and report["cash_support"][m]==dict(archive=a,issuer=b)
        print(m,n,a,b)
    else:
        for asset,indices in db.execute("""select asset_class,list(i) from gaps join gold using(id,k)
           where market=? and currency='KRW' group by id,k,asset_class having countif(role!='holding')=0""",[m]).fetchall():
            feed="ETF" if asset=="ETF" else "KOSPI" if m=="KO" else "KOSDAQ"
            dates={(feed,d) for i in indices for d in meta[m]["days"][i-1:i+2]}
            all_days.update(dates)
            size[str(len(dates))]+=1
assert size==report["korea"]["request_counts"]
assert all_days=={(feed,day):n for feed,day,n in report["korea"]["priority"]}
print("Korea",sum(size.values()),len(all_days))
for m,k,d,status in report["cash"]:
    assert db.execute("select status from events where market=? and id=? and ex_date=?",[m,k,d]).fetchall()==[(status,)]
days=meta["SA"]["days"]
strict=set(db.execute("select id,i from read_parquet(?)",[str(root/"SA.parquet")]).fetchall())
extra={(r["id"],i) for r in json.loads((wide/"chains.json").read_bytes())["paths"] if r["candidate"]
       for c in r["chains"] for i in range(days.index(c["start"]),days.index(c["end"])+1)}
assert len(extra)==report["brazil"]["candidate_marks"]
for p in json.loads((wide/"corrected/resolved.json").read_bytes())["comparisons"]:
    plan=p["plan"]
    if plan["market"]!="SA":
        continue
    starts=[i for i,d in enumerate(days) if int(d[:4])==plan["start"] and d[:7]!=days[i-1][:7] and int(d[5:7])%3==1]
    ends=starts[1:]+[max(i for i,d in enumerate(days) if int(d[:4])==plan["end"])]
    for metric in ("momentum_63 desc","volatility_63 asc"):
        ok=True
        for i,j in zip(starts,ends):
            picks=db.execute(f"""select id from gold where market='SA' and currency=? and asset_class=?
                and k=? and isin_lines=1 and cash_flag='' order by {metric},id limit 3""",
                [plan["currency"],plan["asset"],i]).fetchall()
            ok &= len(picks)==3 and all((k,t) in strict or (i<t<j and (k,t) in extra)
                                       for k, in picks for t in range(i,j+1))
        assert not ok
assert report["brazil"]["pilot_legs"]==0
print("B3 and distribution evidence matched")
