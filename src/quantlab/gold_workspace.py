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
    if getattr(studio,"approved_generation",None)==raw:
        return studio.dashboard_assets
    assets=prepare(studio,raw)
    studio.dashboard_assets=assets
    studio.approved_generation=raw
    return assets


def prepare(studio,raw):
    root=studio.gold_workspace
    require(root.is_dir() and not root.stat().st_mode & 0o077, "Use a private workspace directory")
    config=json.loads(raw)
    info=inventory(Path(config["inventory"]),config["sha256"])
    data=build(studio.gold_folder,studio.gold_readiness,Path(config["verified"]))
    data["inventory"]=info
    n=info["checkpoint"]["responses"]
    with closing(database(studio)) as db, db:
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
const generation=data.generated+data.inventory.checkpoint.sha256+data.evidence;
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
    generation=data["generated"]+info["checkpoint"]["sha256"]+data["evidence"]
    return {"/data-quality-version":(json.dumps(dict(generation=generation)).encode(),"application/json"),
            "/data-quality":(html.encode(),"text/html"),
            "/coverage-report.js":(script.encode(),"application/javascript")}


def library(studio,request,snapshot,meta):
    require(hasattr(studio,"gold_workspace") and request.get("snapshot")==snapshot,
            "Choose the matching private workspace")
    with closing(database(studio)) as db, db:
        if request["action"]=="gold_save":
            key=request["check"]
            require(isinstance(key,str) and re.fullmatch("[0-9a-f]{64}",key),"Invalid result ID")
            validate(request["plan"],meta)
            plan=json.dumps(request["plan"],allow_nan=False)
            db.execute("insert or ignore into runs values (?,?,?)",(key,snapshot,plan))
            require(db.execute("select snapshot,plan from runs where digest=?",(key,)).fetchone()
                    ==(snapshot,plan),"Conflicting saved recipe")
        return dict(items=[dict(check=k,encoded=p) for k,p in db.execute(
            "select digest,plan from runs where snapshot=? order by rowid desc",(snapshot,))])
