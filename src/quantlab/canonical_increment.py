"""Append-only, immutable EODHD overlays. Re-run after each successful projection refresh."""
from collections import defaultdict
from contextlib import closing,contextmanager
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

from quantlab import canonical_returns as cr
from quantlab.canonical_history import PANEL
from quantlab.canonical_panel import MASTER
from quantlab.codec import json_bytes
from quantlab.normalization_review import CONFIG,PIN,dates,frozen,h,publish,snap,world,world_quality
from quantlab.qualified_replay import checked
from quantlab.universe_returns import export


@contextmanager
def snapshot():
    # Do not hold a reader lock while rebuilding returns or fingerprinting receipts.
    src=dates.DEFAULT_DATABASE
    with TemporaryDirectory() as tmp:
        dest=Path(tmp)/"copy.duckdb"
        with duckdb.connect(str(src),read_only=True,config=CONFIG):
            h.require(not Path(str(src)+".wal").exists() and ctypes.CDLL(None).clonefile(
                os.fsencode(src),os.fsencode(dest),0)==0,"Retry after clean collector refresh")
        with duckdb.connect(str(dest),read_only=True,config=CONFIG) as db:
            yield db


def source_check(source,prior,through):
    hasher=hashlib.sha256()
    for item in world.entries(source,0,through):
        world.fingerprint(hasher,item)
        if item[0]==prior["through"]:
            h.require(hasher.hexdigest()==prior["source"],"Changed raw archive prefix")
        if item[0]>prior["through"]:
            h.inflate(item[-1],item[2])
    return hasher.hexdigest()


def verify(db,base,prior):
    world.check_schema(db)
    saved=db.execute("SELECT * FROM checkpoint").fetchone()
    n=saved[3]
    h.require(n>=prior["through"]>=frozen(db,base/"archive-splits-next"),"Projection regressed")
    lineage,old=world_quality.receipt_lineage(db,prior_count=prior["through"])
    h.require(old==prior["lineage"],"Changed receipt metadata")
    h.require(not db.execute("""SELECT 1 FROM receipts WHERE id>? AND kind NOT IN
        ('eod','splits','div') LIMIT 1""",[prior["through"]]).fetchone(),"New directory requires master rebuild")
    with closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as source:
        digest=source_check(source,prior,n)
    h.require(saved[4]==digest and saved[5]==world.table_checks(db),"Unverified projection")
    return dict(through=n,lineage=lineage,source=digest,projection=world._projection_key(saved))


def feeds(db,after):
    db.execute("""CREATE TEMP TABLE changed AS
        SELECT market,code,max(id) FILTER(kind='eod') AS id,max(id) FILTER(kind='div') AS div_id,
        max(id) FILTER(kind='splits') AS split_id,count(*) AS endpoints
        FROM receipts JOIN (SELECT DISTINCT market,code FROM receipts WHERE id>?)
        USING(market,code) GROUP BY ALL""",[after])
    h.require(db.execute("""SELECT count(*)=count(l.listing_id) AND
        countif(l.eod_id IS NOT NULL OR endpoints>3)=0 FROM changed c
        LEFT JOIN registry l USING(market,code)""").fetchone()[0],"Directory mismatch or overwritten price")
    db.execute("""CREATE TEMP TABLE additions AS WITH lost AS (
        SELECT id,count(*) AS n FROM rejects GROUP BY id)
        SELECT c.id,c.market,c.code,l.currency,l.asset_class,p.source_rows,p.sha256 AS price_hash,
          d.id AS div_id,d.sha256 AS div_hash,d.source_rows AS dividends,s.id AS split_id,
          s.sha256 AS split_hash,s.source_rows AS splits,coalesce(rd.n,0)+coalesce(rs.n,0) AS action_rejects,
          coalesce(rp.n,0) AS price_rejects
        FROM changed c JOIN registry l USING(market,code) JOIN receipts p ON p.id=c.id
        JOIN receipts d ON d.id=c.div_id JOIN receipts s ON s.id=c.split_id
        LEFT JOIN lost rd ON rd.id=d.id LEFT JOIN lost rs ON rs.id=s.id LEFT JOIN lost rp ON rp.id=p.id
        WHERE endpoints=3 ORDER BY c.id""")
    total,complete=db.execute("SELECT count(*),countif(endpoints=3) FROM changed").fetchone()
    h.require(complete==db.execute("SELECT count(*) FROM additions").fetchone()[0],"Incomplete feed join")
    return total,complete


def actions(db):
    cr.aggregate(db,"additions","events")
    h.require(db.execute("""SELECT coalesce(sum(events),0) FROM events""").fetchone()[0]==
              db.execute("SELECT coalesce(sum(dividends+splits-action_rejects),0) FROM additions").fetchone()[0],
              "Missing actions")


def calculate(db,n,root):
    calendars=np.full(n+1,-1,np.int8)
    holds=np.zeros(n+1,bool)
    sessions=np.full((len(cr.CAL),cr.STRIDE),-1,np.int32)
    for i,(m,venue) in enumerate(cr.CAL.items()):
        ids=db.execute("SELECT id,action_rejects FROM additions WHERE market=?",[m]).fetchall()
        if not ids:
            continue
        days=cr.xc.get_calendar(venue,start="1962-01-01",end="2026-12-31").sessions
        sessions[i,days.to_numpy().astype("datetime64[D]").astype(int)+10000]=np.arange(len(days))
        for rid,lost in ids:
            calendars[rid]=i
            holds[rid]=lost>0
    rejected=cr.dated_rejects(db,"additions",holds)
    jobs=db.execute("SELECT id,source_rows FROM additions ORDER BY id").fetchall()
    h.require((calendars>=0).sum()==len(jobs),"Unsupported market")
    h.require(not db.execute("""SELECT 1 FROM prices JOIN additions USING(id)
        WHERE session NOT BETWEEN '1962-01-01' AND '2026-12-31' LIMIT 1""").fetchone(),"Extend calendar first")
    counts=np.zeros(len(cr.STATUS),np.int64)
    chunk=0
    for lo,hi in cr.blocks(jobs,750000):
        sql=cr.BARS.split("UNION ALL")[0].replace("FROM prices WHERE","FROM prices JOIN additions USING(id) WHERE")
        b=db.execute(sql+" ORDER BY rid,seq",[lo,hi]).fetchnumpy()
        if not len(b["rid"]):
            continue
        e=db.execute("""SELECT id::INT rid,(ex_date-DATE '1970-01-01')::INT AS day,
            kind='cash' AS cash,events,factor,aggregated,coalesce(amount,'NaN'::DOUBLE) amount,wrong_unit
            FROM events WHERE id BETWEEN ? AND ?""",[lo,hi]).fetchnumpy()
        result=cr.calculate(b,e,calendars,holds,sessions,rejected)
        counts+=np.bincount(result.status,minlength=len(cr.STATUS))
        db.register("frame",result)
        export(db,"SELECT * REPLACE(session::DATE AS session) FROM frame",root/f"daily-{chunk:04d}.parquet")
        db.unregister("frame")
        chunk+=1
    h.require(counts.sum()==db.execute("SELECT coalesce(sum(source_rows-price_rejects),0) FROM additions")
              .fetchone()[0],"Unaccounted bars")
    return dict(zip(cr.STATUS,counts.tolist()))


def build(db,base,prior,current,parent,root):
    db.read_parquet(str(base/"master-v1/listings.parquet")).create_view("registry")
    total,complete=feeds(db,prior["through"])
    actions(db)
    counts=calculate(db,current["through"],root)
    from quantlab.action_screen import batch
    action_counts=batch(db,root)
    queries={
        "feeds":"SELECT * FROM additions ORDER BY id",
        "listings":"SELECT l.* REPLACE(a.id AS eod_id) FROM registry l JOIN additions a USING(market,code) ORDER BY a.id",
        "pending":"SELECT * FROM changed WHERE endpoints<3 ORDER BY market,code",
        "actions":"SELECT * FROM events ORDER BY id,ex_date",
        "splits":"SELECT a.id AS eod_id,s.* FROM additions a JOIN splits s ON a.split_id=s.id ORDER BY a.id,s.ordinal",
        "distributions":"SELECT a.id AS eod_id,d.* FROM additions a JOIN distributions d ON a.div_id=d.id ORDER BY a.id,d.ordinal",
        "rejects":"SELECT j.* FROM rejects j JOIN receipts r USING(id) JOIN additions a USING(market,code) ORDER BY j.id,j.ordinal",
    }
    for name,sql in queries.items():
        export(db,sql,root/(name+".parquet"))
    stats=db.execute("""SELECT countif(market='US' AND asset_class='ETF'),
        coalesce(sum(price_rejects),0),coalesce(sum(action_rejects),0),coalesce(sum(source_rows),0)
        FROM additions""").fetchone()
    report=dict(schema=1,checkpoint=PIN,panel=PANEL,master=MASTER,parent=parent,prior=prior,current=current,
                calendar=cr.xc.__version__,changed=total,completed=complete,pending=total-complete,
                statuses=counts,action_screen=action_counts,bars=sum(counts.values()),us_etfs=stats[0],price_rejects=stats[1],
                action_rejects=stats[2],source_rows=stats[3],certified=False,
                files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(report))
    print({k:v for k,v in report.items() if k!="files"},flush=True)


def prior_state(base,previous):
    catalog=checked(base/"panel-v1",PANEL)
    h.require(catalog["master"]==MASTER,"Wrong base master")
    checked(base/"master-v1",MASTER)
    h.require(snap.sha(base/"canonical-v3/summary.json")==catalog["returns"] and
              json.loads((base/"canonical-v3/summary.json").read_bytes())["calendar"]==cr.xc.__version__,
              "Return base or calendar changed")
    initial=base/"archive-splits-next/summary.json"
    h.require(snap.sha(initial)==PIN,"Wrong initial report")
    cp=json.loads(initial.read_bytes())["checkpoint"]
    state=dict(through=cp["responses"],source=cp["source_sha256"],lineage=cp["receipt_lineage_sha256"],
               projection=cp["projection_key"])
    parent=PANEL
    for path,pin in previous:
        doc=checked(path,pin)
        h.require(doc["prior"]==state and doc["panel"]==PANEL and doc["parent"]==parent and
                  doc["calendar"]==cr.xc.__version__ and doc["current"]["through"]>state["through"],
                  "Discontinuous increment")
        state,parent=doc["current"],pin
    return state,parent


def normalize(args):
    # Each process opens its own reader, verifies payloads, then writes private staging files.
    path,items=args
    with closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as raw, duckdb.connect(
            config={"threads":1,"memory_limit":"512MB"}) as db:
        world.initialize(db,dates.VINTAGE)
        batch=defaultdict(list)
        for rid,sha in items:
            item=next(world.entries(raw,rid-1,rid))
            h.require(h.digest(item[-1])==sha,"Archive changed while normalizing")
            receipt,rows=world.checked(item,set())
            h.require(receipt[2] in world.TABLES,"Directory change requires rebuild")
            world.stage(batch,receipt,rows)
        for table,records in batch.items():
            world.append(db,table,records)
            export(db,"SELECT * FROM "+table,path/f"{table}-{items[0][0]}.parquet")
        return len(items)


@contextmanager
def direct(prior,limit):
    # The raw SQLite archive is append-only. Rehydrate incomplete prior groups on closure.
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing as mp
    h.require(limit>0,"Positive receipt cap required")
    with closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as raw, duckdb.connect(config=CONFIG) as db, TemporaryDirectory() as tmp:
        root=Path(tmp)
        high=raw.execute("SELECT max(rowid) FROM responses").fetchone()[0]
        target=min(high,prior["through"]+limit)
        h.require(target>=prior["through"],"Truncated source")
        world.initialize(db,dates.VINTAGE)
        hasher=hashlib.sha256()
        lineage=hashlib.sha256()
        changes={job.partition(" ")[2] for job, in raw.execute(
            "SELECT job FROM responses WHERE rowid>? AND rowid<=?",[prior["through"],target])}
        chunks=[]
        group=[]
        size=0
        for item in world.entries(raw,0,target):
            world.fingerprint(hasher,item)
            lineage.update(json_bytes(item[:-1]))
            if item[0]==prior["through"]:
                h.require(hasher.hexdigest()==prior["source"] and lineage.hexdigest()==prior["lineage"],
                          "Changed source prefix")
            if item[0]<=prior["through"] and item[1].partition(" ")[2] not in changes:
                continue
            group.append((item[0],h.digest(item[-1])))
            size+=item[3]
            if size>=90000 or item[0]==target:
                chunks.append((root,group))
                group=[]
                size=0
        if chunks:
            with ProcessPoolExecutor(max_workers=4,mp_context=mp.get_context("spawn")) as pool:
                for i,count in enumerate(pool.map(normalize,chunks)):
                    if i%20==0:
                        print("Verified raw chunks",i+1,len(chunks),flush=True)
            for table in ("receipts","prices","distributions","splits","rejects"):
                files=sorted(str(p) for p in root.glob(table+"-*.parquet"))
                if files:
                    db.execute("DROP TABLE "+table)
                    db.read_parquet(files).create_view(table)
        current=prior if target==prior["through"] else dict(through=target,source=hasher.hexdigest(),
                    lineage=lineage.hexdigest(),projection=None)
        yield db,current


@contextmanager
def inputs(base,prior,raw_limit):
    if raw_limit is not None:
        with direct(prior,raw_limit) as result:
            yield result
    else:
        with snapshot() as db:
            yield db,verify(db,base,prior)


def run(base,out,previous=(),raw_limit=None):
    os.umask(0o077)
    prior,parent=prior_state(base,previous)
    target=snap.destination(out.parent)/out.name
    with (target.parent/".canonical-increment.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with inputs(base,prior,raw_limit) as (db,current):
            if current==prior:
                print("No new receipts",current["through"])
                return
            h.require(current["through"]>prior["through"],"Same size but changed checkpoint")
            if target.exists():
                pin=snap.sha(target/"summary.json")
                state,_=prior_state(base,[*previous,(target,pin)])
                h.require(state==current,"Choose a fresh output and supply the prior release chain")
                print("Already published",pin)
                return
            publish(target,lambda root:build(db,base,prior,current,parent,root))
            print("Published",snap.sha(target/"summary.json"))



def connect(base,previous=None,*,directory=None):
    """Open checked base and deltas as one release. Never infer continuity across listings."""
    from quantlab import canonical_history
    h.require(previous is None or directory is None,"Use one source of incremental versions")
    if previous is None:
        previous=shipped(base)
        if directory is not None:
            pointer=directory/"chain.json"
            h.require(not pointer.is_symlink(),"Redirected chain")
            pins=json.loads(pointer.read_bytes()) if pointer.exists() else []
            h.require(isinstance(pins,list) and all(isinstance(pin,str) for pin in pins),"Invalid chain")
            previous.extend((directory/f"part-{i:06d}",pin) for i,pin in enumerate(pins))
    db=canonical_history.connect(base)
    try:
        prior_state(base,previous)
        if not previous:
            return db
        manifest=json.loads((base/"canonical-v3/summary.json").read_bytes())
        existing=[str(base/"canonical-v3"/k) for k in manifest["files"] if k.startswith("daily-")]
        parts=[(folder,json.loads((folder/"summary.json").read_bytes())) for folder,_ in previous]
        appended=[str(folder/k) for folder,doc in parts for k in doc["files"] if k.startswith("daily-")]
        db.read_parquet(existing+appended).create_view("daily",replace=True)
        for table in ("feeds","actions","distributions","splits"):
            files=[str(folder/(table+".parquet")) for folder,_ in parts]
            db.read_parquet([str(base/"canonical-v3"/(table+".parquet")),*files],union_by_name=True).create_view(table,replace=True)
        db.read_parquet([str(folder/"listings.parquet") for folder,_ in parts]).create_view("updated")
        db.execute("""CREATE TEMP TABLE combined AS SELECT l.* REPLACE(coalesce(u.eod_id,l.eod_id) AS eod_id)
                FROM listings l LEFT JOIN updated u USING(listing_id,security_id,code,market)""")
        db.execute("CREATE OR REPLACE TEMP VIEW listings AS SELECT * FROM combined")
        db.execute("""CREATE OR REPLACE TEMP TABLE instruments AS SELECT f.*,l.listing_id,l.security_id,l.isin,
            l.identity_status,l.reason AS identity_reason,l.observed_at,l.venue FROM feeds f
            JOIN listings l ON l.eod_id=f.id AND l.market=f.market AND l.code=f.code
            AND l.currency IS NOT DISTINCT FROM f.currency AND l.asset_class IS NOT DISTINCT FROM f.asset_class""")
        expected=102699+sum(doc["completed"] for _,doc in parts)
        h.require(db.execute("""SELECT count(*)=count(distinct id) AND count(*)=count(distinct listing_id)
                  AND count(*)=? FROM instruments""",[expected]).fetchone()[0],"Invalid listing attachment")
        if appended:
            db.read_parquet(appended).create_view("new_daily")
        else:
            db.execute("CREATE TEMP VIEW new_daily AS SELECT * FROM daily WHERE false")
        db.read_parquet([str(folder/"feeds.parquet") for folder,_ in parts]).create_view("new_feeds")
        db.execute("""CREATE TEMP TABLE extra AS WITH metrics AS (
            SELECT id,count(*) AS bars,countif(recovered) AS restored,min(session) AS first_session,
            max(session) AS last_session,count(economic) AS built,count(indicative) AS indicative_only,
            countif(status=9) AS matches,countif(status=10) AS cash_method,countif(status=11) AS rounding,
            countif(status=12) AS unexplained,countif(status=13) AS extreme,
            countif((status>=8)<>(economic IS NOT NULL) OR (status=2)<>(indicative IS NOT NULL)) AS errors
            FROM new_daily GROUP BY id)
            SELECT * FROM instruments LEFT JOIN metrics USING(id) WHERE id IN (SELECT id FROM new_feeds)""")
        h.require(db.execute("""SELECT countif(coalesce(bars,0)<>source_rows-price_rejects OR errors>0)=0
                  FROM extra""").fetchone()[0],"Invalid delta history")
        db.execute("CREATE TEMP TABLE previous_coverage AS SELECT * FROM coverage")
        db.execute("CREATE OR REPLACE TEMP VIEW coverage AS SELECT * FROM previous_coverage UNION ALL BY NAME SELECT * FROM extra")
        return db
    except BaseException:
        db.close()
        raise


ADDITIONAL = ("44c40e9993f7dca4d1e218a54bf218bbd6309c4c2b90765e1617486ccd5ec8ac",
              "d767c3c6f38c7eb4d77e3109479af8d71045dea4c5c9615593657c3d899a69da")


def shipped(base):
    """Select only complete pinned initial increments when installed with the archive."""
    parts=[(base/"incremental-v1","25266b1340ff00240d6a204f4be554bf9dbc879bc4be39ee74377237e1387d5b"),
           (base/"incremental-v2","37b54a86bc42e0e2939454ec6815b2d62c7d5e557d32a10f9f87c39e35a3c2cc")]
    extra=[(base/f"incremental-v{i}",pin) for i,pin in enumerate(ADDITIONAL,3)]
    if any(path.exists() for path,_ in extra) or base.name=="4d1b605206221f5092200b78a32d18a098e3b494f36468e893959d39277456be":
        parts.extend(extra)
    if not any(path.exists() for path,_ in parts):
        return []
    prior_state(base,parts)
    return parts


def advance(base,directory,limit):
    """One scheduled tick. Pointer publication follows validation of every named release."""
    os.umask(0o077)
    folder=snap.destination(directory)
    pointer=folder/"chain.json"
    with (folder/".tick.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        h.require(not pointer.is_symlink(),"Redirected chain")
        pins=json.loads(pointer.read_bytes()) if pointer.exists() else []
        h.require(isinstance(pins,list) and all(isinstance(pin,str) for pin in pins),"Invalid chain")
        previous=shipped(base)+[(folder/f"part-{i:06d}",pin) for i,pin in enumerate(pins)]
        out=folder/f"part-{len(pins):06d}"
        if not out.exists():
            run(base,out,previous,limit)
        if not out.exists():
            return
        pin=snap.sha(out/"summary.json")
        prior_state(base,[*previous,(out,pin)])
        with TemporaryDirectory(dir=folder) as tmp:
            path=Path(tmp)/"chain"
            with path.open("xb") as f:
                f.write(json_bytes([*pins,pin]))
                f.flush()
                os.fsync(f.fileno())
            path.replace(pointer)
        print("Published chain",snap.sha(pointer))

if __name__=="__main__":
    args=sys.argv[1:]
    if args[0]=="--advance":
        _,base,target,limit=args
        advance(Path(base),Path(target),int(limit))
        sys.exit(0)
    raw_limit=int(args[1]) if args[0]=="--raw-limit" else None
    base,out,*prior=args[2:] if raw_limit is not None else args
    h.require(len(prior)%2==0,"Supply ordered pairs of prior increment paths and hashes")
    run(Path(base),Path(out),[(Path(path),pin) for path,pin in zip(prior[::2],prior[1::2])],raw_limit)
