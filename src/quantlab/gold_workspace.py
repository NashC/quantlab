"""Private, opt-in workspace. Store experiment recipes, never trust saved performance."""
from contextlib import closing
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3

from quantlab.gold_dashboard import build
from quantlab.gold_lab import validate
from quantlab.historian import require


def inventory(path, digest):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest()==digest, "Unrecognized inventory delivery")
    data = json.loads(raw)
    require(isinstance(data,dict) and all(isinstance(data.get(k),dict) for k in
            ("checkpoint","jobs","common_stock_eod_inventory","eod_reserved_to_received_ms")),
            "Missing dashboard sections")
    count = data["checkpoint"].get("responses")
    lat=data["eod_reserved_to_received_ms"]
    require(re.fullmatch("[0-9a-f]{64}",str(data["checkpoint"].get("sha256")))
            and set(data["jobs"])=={"exchanges","active","delisted","eod","div","splits"}
            and set(data["common_stock_eod_inventory"])=={"active","delisted"}
            and all(type(data.get(k)) is int and data[k]>=0 for k in
                    ("calendar_repair_months","calendar_unresolved_months"))
            and all(type(lat.get(k)) in (float,int) and math.isfinite(lat[k]) for k in ("median","p95"))
            and 0<=lat["median"]<=lat["p95"],"Incomplete or invalid inventory metrics")
    json.dumps(data,allow_nan=False)
    require(data["cutoff"]=="2020-12-31" and type(count) is int and count>0
            and all(type(n) is int and n>=0 for n in data["jobs"].values())
            and sum(data["jobs"].values())==count, "Invalid inventory totals")
    for r in data["common_stock_eod_inventory"].values():
        require(all(type(r[k]) is int and r[k]>=0 for k in ("listings","held","missing","received"))
                and r["listings"]==r["received"]+r["held"]+r["missing"], "Invalid stock intake")
    return data


def database(studio):
    path=studio.gold_workspace/"research.sqlite"
    require(not path.is_symlink(),"Choose a private database")
    return sqlite3.connect(path, timeout=3)


def refresh(studio):
    """Only a replacement of the private approval file triggers a new generation."""
    source=studio.gold_workspace/"sources.json"
    raw=source.read_bytes()
    folder=getattr(studio,"gold_deliveries",None)
    published=(folder/"published.json").read_bytes() if folder else None
    if getattr(studio,"approved_generation",None)==(raw,published):
        return studio.dashboard_assets
    if published is not None:
        previous=getattr(studio,"approved_generation",(None,None))[1]
        if previous:
            before,after=map(json.loads,(previous,published))
            require(after==before or after["responses"]>before["responses"],
                    "Older or conflicting published delivery")
    assets=prepare(studio,raw,delivery_history(folder,published) if folder else [])
    studio.dashboard_assets=assets
    studio.approved_generation=(raw,published)
    return assets


def prepare(studio,raw,deliveries):
    root=studio.gold_workspace
    require(root.is_dir() and not root.stat().st_mode & 0o077, "Use a private workspace directory")
    config=json.loads(raw)
    info=inventory(Path(config["inventory"]),config["sha256"])
    data=build(studio.gold_folder,studio.gold_readiness,Path(config["verified"]))
    if hasattr(studio,"gold_long"):
        from quantlab.gold_dashboard import research_summary
        data["research"]=research_summary(studio.gold_long.parent)
    if hasattr(studio,"silver_folder"):
        from quantlab.world_blockers import dashboard
        data["worldCoverage"]=dashboard(studio.silver_folder)
    data["inventory"]=info
    data["deliveries"]=deliveries
    data["generation"]=sha256(raw+json.dumps(deliveries).encode()).hexdigest()
    n=info["checkpoint"]["responses"]
    with closing(database(studio)) as db, db:
        db.execute("create table if not exists templates (snapshot text,name text collate nocase,plan text,primary key(snapshot,name))")
        db.execute("create table if not exists runs (digest text primary key,snapshot text,plan text)")
        db.execute("create table if not exists history (receipts integer primary key, digest text, eod integer)")
        db.execute("begin immediate")
        existing=db.execute("select digest from history where receipts=?",(n,)).fetchone()
        require(not existing or existing[0]==config["sha256"], "Conflicting inventory vintage")
        require(n>=db.execute("select coalesce(max(receipts),0) from history").fetchone()[0],
                "Older inventory requested")
        db.execute("insert or ignore into history values (?,?,?)",(n,config["sha256"],info["jobs"]["eod"]))
        data["history"]=db.execute("select receipts,eod from history order by receipts").fetchall()
    template=Path(__file__).with_name("gold_dashboard.html").read_text()
    page=template.replace("/*DATA*/",json.dumps(data,allow_nan=False).replace("<",r"\u003c"))
    before,script=page.split("<script>")
    script,after=script.split("</script>")
    html=before.replace("<main>",'<main><a href="/etf-lab#goldPanel">Return to Gold backtests</a>')+'<script src="/coverage-report.js"></script>'+after
    script += """
// Preserve selections while open. Refresh only when the approved report changes.
const generation=data.generation;
const verifiedStamp=get("stamp").textContent;
setInterval(async()=>{
 try{
  const response=await fetch("/data-quality-version",{cache:"no-store"});
  if(!response.ok)throw Error();
  if((await response.json()).generation!==generation){
   const query=new URLSearchParams({venue:get("venue").value,asset:get("asset").value});
   location.replace("#"+query);location.reload();
  }else get("stamp").textContent=verifiedStamp;
 }catch{get("stamp").textContent="Refresh failed · showing last verified report "+data.generated;}
},60000);
"""
    generation=data["generation"]
    return {"/data-quality-version":(json.dumps(dict(generation=generation)).encode(),"application/json"),
            "/data-quality":(html.encode(),"text/html"),
            "/coverage-report.js":(script.encode(),"application/javascript")}


def library(studio,request,snapshot,meta):
    require(hasattr(studio,"gold_workspace") and request.get("snapshot")==snapshot,
            "Choose the matching private workspace")
    with closing(database(studio)) as db, db:
        if request["action"]=="gold_template":
            name=request["name"]
            require(isinstance(name,str) and name==name.strip() and name.isprintable()
                    and 1<=len(name)<=60,"Use a configuration name of 1–60 characters")
            validate(request["plan"],meta)
            plan=json.dumps(request["plan"],sort_keys=True,allow_nan=False)
            db.execute("insert or ignore into templates values (?,?,?)",(snapshot,name,plan))
            require(db.execute("select plan from templates where snapshot=? and name=?",
                               (snapshot,name)).fetchone()==(plan,), "Choose another name to preserve the original")
        if request["action"]=="gold_save":
            key=request["check"]
            require(isinstance(key,str) and re.fullmatch("[0-9a-f]{64}",key),"Invalid result ID")
            validate(request["plan"],meta)
            plan=json.dumps(request["plan"],allow_nan=False)
            db.execute("insert or ignore into runs values (?,?,?)",(key,snapshot,plan))
            require(db.execute("select snapshot,plan from runs where digest=?",(key,)).fetchone()
                    ==(snapshot,plan),"Conflicting saved recipe")
        templates=[dict(name=n,plan=json.loads(p)) for n,p in db.execute(
            "select name,plan from templates where snapshot=? order by name",(snapshot,))]
        return dict(templates=templates,items=[dict(check=k,encoded=p) for k,p in db.execute(
            "select digest,plan from runs where snapshot=? order by rowid desc",(snapshot,))])


def delivery_history(folder, published):
    """Use the producer's published high-water mark. Ignore newer staging folders."""
    import gzip
    from datetime import date
    tip=json.loads(published)
    last=tip['responses']
    require(type(last) is int and last>0,"Bad delivery count")
    rows=[]
    for n in sorted(int(x.name) for x in folder.iterdir() if re.fullmatch('[1-9][0-9]*',x.name)
                    and int(x.name)<=last and (x/'verified.json').is_file())[-30:]:
        root=folder/str(n)
        cp=json.loads((root/'verified.json').read_bytes())
        require(re.fullmatch('[0-9a-f]{64}',str(cp.get("sha256"))) and cp['responses']==n and (n!=last or cp==tip),"Delivery mismatch")
        payload=(root/'signals.json.gz').read_bytes()
        require(sha256(payload).hexdigest()==(root/'payload.sha256').read_text().strip(),
                "Changed delivery")
        signals=json.loads(gzip.decompress(payload))
        require(signals['checkpoint']==cp,"Wrong signal checkpoint")
        seen=set()
        months=0
        for venue,code,key,cohort,population,dates in signals['us']:
            require(venue=='US' and (cohort,key) not in seen and dates and
                    len({d[:7] for d in dates})==len(dates) and dates==sorted(dates) and
                    all(date.fromisoformat(d)<=date(2020,12,31) for d in dates),
                    "Invalid US discovery history")
            seen.add((cohort,key))
            months+=len(dates)
        rows.append([n,len(seen),months])
    require(rows and rows[-1][0]==last,"Missing published delivery")
    return rows
