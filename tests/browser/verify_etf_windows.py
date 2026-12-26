"""Cross-check a generated private workspace against the frozen US signal file."""
from pathlib import Path
import duckdb, json, subprocess, collections, tempfile, math
from quantlab.gold_mark_replay import account
import sys
root,p=map(Path,sys.argv[1:])
s=(root/'Strategy Builder.html').read_text()
d=json.JSONDecoder().raw_decode(s.split("location.hash==='#etf'?",1)[1])[0]
db=duckdb.connect(config={"threads":2})
db.read_parquet(str(p/"gold.parquet")).create_view("g")
db.read_parquet(str(p/"US.parquet")).create_view("t")
calendar=json.loads((p/"execution.json").read_bytes())["markets"]["US"]["days"]
for year,signals,complete in d["stats"]["spans"]:
 start=next(i for i,x in enumerate(calendar) if x>=str(year))
 counts=db.execute("""with eligible as (
    select id from g where market='US' and asset_class='ETF' and currency='USD'
    and isin<>'' and isin_lines=1 and cash_flag='' and k>=?
    group by id having count(distinct k)=?
 ), strict as (
    select id from t where i>=? and isfinite(px) and px>0 and ret>-1 and isfinite(ret)
    group by id having count(distinct i)=?
 ) select count(*),count(strict.id) from eligible left join strict using(id)""",
 [start,12*(2021-year),start,len(calendar)-start]).fetchone()
 assert counts==(signals,complete)
for metric in d["quarters"][0]["picks"]:
 order='asc' if metric=='volatility_63' else 'desc'
 rows=db.sql(f"""select fill,id,code from g where market='US' and asset_class='ETF' and currency='USD'
 and isin is not null and isin<>'' and isin_lines=1 and cash_flag='' and month(fill) in (1,4,7,10)
 qualify row_number() over(partition by k order by {metric} {order},id)<=10
 order by fill,{metric} {order},id""").fetchall()
 expected=[(q['days'][0],key,c) for q in d['quarters'] for key,c in q['picks'][metric]]
 assert [(str(day),k,c) for day,k,c in rows]==expected
print('1600 rankings matched')
js="""require('./src/quantlab/etf_local_cost.js');require('./src/quantlab/gold_continuous.js');
const d=require(process.argv[1]),out=[];
for(let first=0;first<40;first++)for(let last=first;last<40;last++)for(let rule of Object.keys(d.quarters[0].picks)){
 const p={first,last,rule,count:10,policy:'strict',bp:5};
 const a=continuousLeg(d,p),b=continuousLeg(d,p,'SPY');
 out.push([rule,first,last,a.reason||b.reason?null:[a,b]]);
} console.log(JSON.stringify(out));"""
with tempfile.TemporaryDirectory() as t:
 f=Path(t)/'panel.json';f.write_text(json.dumps(d))
 records=json.loads(subprocess.check_output(['node','-e',js,str(f)]))
for q in d["quarters"]:q["tape"]={int(k):v for k,v in q["tape"].items()}
hits=collections.Counter();days=0
for rule,i,j,legs in records:
 qs=d["quarters"][i:j+1]
 missing=False
 for k,q in enumerate(qs):
  for key,c in q['picks'][rule]+[[22492,'SPY']]:
   if None in q['tape'][key][:len(q["days"])+int(k<j-i and c!='SPY')]:missing=True
 assert missing==(legs is None)
 if not legs:continue
 hits[rule]+=1
 for symbol,x in zip([None,22492],legs):
  y=account(qs,rule,{},symbol)
  for key in ['nav','fees','drawdown','turnover']:assert abs(x[key]-y[key])<1e-10
  assert max(abs(a-b) for a,b in zip(x["path"],y["path"],strict=True))<1e-10
 days+=len(legs[0]["path"])
assert dict(hits)=={x["rule"]:x["ready"] for x in d["windows"]}
assert len(records)==3280 and len(d["stats"]["months"])==120
print(len(records),hits,days,d["review"]["counts"])

from quantlab.gold_incremental import QualificationIndex
from quantlab.gold_window_gaps import window_gaps
from copy import deepcopy
index=QualificationIndex(d)
approved=set()
initial=index.ready.copy()
for mark in d["reviewedRuns"]["marks"].values():
 approved.add((mark["key"],mark["day"]))
 revised=deepcopy(d)
 for m in d["reviewedRuns"]["marks"].values():
  if (m["key"],m["day"]) in approved:
   revised["quarters"][m["quarter"]]["tape"][m["key"]][m["offset"]]=m["value"]
 touched=index.update(index.release,approved)
 expected=set()
 for rule,i,j,_ in records:
  held=revised["quarters"][i:j+1]
  if all(None not in q["tape"][key][:len(q["days"])+int(k<j-i and key!=22492)]
         for k,q in enumerate(held) for key,_ in q["picks"][rule]+[[22492,"SPY"]]):
   expected.add((rule,i,j))
 assert index.ready==expected
 full=window_gaps(revised)
 for group in full:
  assert group["ready"]==sum(x[0]==group["rule"] for x in index.ready)
 assert index.update(index.release,approved)==0
 print(len(approved),touched,len(index.ready))
assert index.ready-initial=={(x["rule"],x["first"],x["last"]) for x in d["reviewedRuns"]["cases"] if x["day"] in {day for key,day in approved}}
index.update(index.release,[])
assert index.ready==initial
print("Incremental additions, idempotence and revocations match the original grid")

# Count residual events directly from revised held paths and overnight boundaries.
residual=collections.Counter()
for rule,i,j,_ in records:
 cells=set()
 for n in range(i,j+1):
  q=revised["quarters"][n]
  for key,code in q["picks"][rule][:10]+[[22492,"SPY"]]:
   for day,value in zip(q["days"],q["tape"][key]):
    if value is None:
     cells.add((code,day))
   if n<j and key!=22492 and q["tape"][key][-1] is None:
    cells.add((code,revised["quarters"][n+1]["days"][0]))
 residual[frozenset(cells)]+=1
report=d["reviewedRuns"]["remaining"]
assert residual.pop(frozenset())==report["ready"]==586
assert sum(residual.values())==report["blocked"]==2694
assert {frozenset(map(tuple,row["cells"])):row["windows"] for row in report["rows"]}=={
 cells:n for cells,n in residual.items() if len(cells)<=2}
print("Outstanding singles and pairs matched",report["singles"],report["pairs"])
