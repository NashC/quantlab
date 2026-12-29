"""Content-pinned SQLite revisions for offline corporate action comparisons."""
from contextlib import closing, contextmanager
import csv
from fractions import Fraction
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from quantlab import economic_series, quality_snapshot as snap, top20_returns
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.history_grades import ECONOMIC
from quantlab.split_sensitivity import CASES

EXTREMES = "72cd99cc5ee82ad449f2b8f265a125f7407b10b451b818135b12b892490b7bdb"
UPRO_REPORT = "2c007ac91681bc9332c6ec79264056a2cd6d1074ed418c8123d64636181a8816"
DDL = """
PRAGMA foreign_keys=ON;
CREATE TABLE versions(version INTEGER PRIMARY KEY,parent INTEGER REFERENCES versions,
 name TEXT UNIQUE NOT NULL,scope TEXT NOT NULL CHECK(scope IN ('original','documented','hypothetical')),
 CHECK(parent IS NULL OR parent<version));
CREATE TABLE revisions(version INTEGER REFERENCES versions, code TEXT,session TEXT,
 old_factor TEXT NOT NULL,new_factor TEXT NOT NULL, eod_sha256 TEXT NOT NULL,
 split_sha256 TEXT NOT NULL,evidence TEXT NOT NULL,
 PRIMARY KEY(version,code,session)) WITHOUT ROWID;
CREATE TABLE inputs(name TEXT PRIMARY KEY,sha256 TEXT NOT NULL);
"""


def build(series,extremes,upro,root):
    meta=economic_series.verify(series,ECONOMIC)
    require(snap.sha(upro)==UPRO_REPORT and snap.sha(extremes/"summary.json")==EXTREMES,
            "Unexpected evidence")
    prior=json.loads(upro.read_bytes())
    report=json.loads((extremes/"summary.json").read_bytes())
    require(prior["snapshot"]==meta["snapshot"] and prior["sources"]==top20_returns.UPRO
            and report["series"]==ECONOMIC and
            snap.sha(extremes/"selected-moves.csv")==report["files"]["selected-moves.csv"],
            "Evidence mismatch")
    with (series/"receipts.csv").open(newline="") as f:
        hashes={(r["code"],r["kind"]):r["sha256"] for r in csv.DictReader(f)}
    with (extremes/"selected-moves.csv").open(newline="") as f:
        candidates={(r["code"],r["session"]):r for r in csv.DictReader(f)
                    if r["classification"]=="split_hypothesis"}
    require(set(candidates)=={(c,d) for c,d,_ in CASES},"Different candidate set")
    path=root/"corrections.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(DDL)
        db.executemany("INSERT INTO inputs VALUES (?,?)",[
            ("release",meta["snapshot"]),("series",ECONOMIC),("extreme_review",EXTREMES),
            ("upro_report",UPRO_REPORT)])
        db.executemany("INSERT INTO versions VALUES (?,?,?,?)",[
            (0,None,"as_received","original"),(1,0,"upro_terms","documented"),
            (2,1,"four_suspected_splits","hypothetical")])
        def add(v,c,d,old,new,source):
            db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?)",
                (v,c,d,old,new,hashes[c,"eod"],hashes[c,"splits"],source))
        for d,url in sorted(top20_returns.UPRO.items()):
            add(1,"UPRO",d,"959692/319897","3",url)
        for c,d,k in CASES:
            r=candidates[c,d]
            require(r["receipt"]==hashes[c,"eod"] and
                    Fraction(r["hypothetical_share_factor"])==Fraction(1,k),"Changed split evidence")
            add(2,c,d,"1",str(Fraction(1,k)),EXTREMES)
        db.commit()
        require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"Invalid ledger")
    path.chmod(0o400)
    summary=dict(snapshot=meta["snapshot"],series=ECONOMIC,certified=False,
                 files={path.name:snap.sha(path)})
    (root/"summary.json").write_bytes(json_bytes(summary))
    print(summary,snap.sha(root/"summary.json"))


def read(root,pin,version,key):
    require(snap.sha(root/"summary.json")==pin,"Wrong ledger version")
    meta=json.loads((root/"summary.json").read_bytes())
    path=root/"corrections.sqlite"
    require(meta["snapshot"]==key and meta["series"]==ECONOMIC and
            snap.sha(path)==meta["files"][path.name],"Changed correction database")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        db.row_factory=sqlite3.Row
        require(db.execute("SELECT 1 FROM versions WHERE version=?",(version,)).fetchone(),
                "Unknown revision")
        return [dict(r) for r in db.execute("""WITH RECURSIVE lineage(v) AS (
            SELECT ? UNION ALL SELECT parent FROM versions JOIN lineage ON version=v
            WHERE parent IS NOT NULL)
            SELECT * FROM revisions JOIN versions USING(version)
            WHERE version IN (SELECT v FROM lineage) ORDER BY version,session,code""",(version,))]


@contextmanager
def checkout(data,days,codes,changes,*,hypotheses=False):
    """Apply to a private in-memory replay, then restore exact values even on failure."""
    undo=[]
    try:
        for r in changes:
            i,j=days.index(r["session"]),codes.index(r["code"])
            assumed=r["scope"]=="hypothetical"
            require(i>0 and (r["scope"]=="documented" or assumed and hypotheses),
                    "Unapproved scenario scope")
            old,new=map(lambda k:Fraction(r[k]),("old_factor","new_factor"))
            require(old>0 and new>0 and old!=new and bool(data["event"][i-1,j])==(old!=1),
                    "Unexpected event state")
            gross=data["close"][i,j]/data["close"][i-1,j]
            require(all(abs(data[k][i-1,j]+1-gross*float(old))<1e-12 for k in ("ret","discount")),
                    "Different original gross return")
            if assumed:
                require(abs(gross*float(new)-1)<.15 and abs(1+data["vendor"][i-1,j]-gross)<=.0001,
                        "Recheck assumed split")
            def set_cell(k,value):
                undo.append((k,i-1,j,data[k][i-1,j]))
                data[k][i-1,j]=value
            for k in ("ret","discount"):
                set_cell(k,gross*float(new)-1)
            if assumed:
                set_cell("vendor",(data["vendor"][i-1,j]+1)*float(new)-1)
            set_cell("event",True)
        yield data
    finally:
        for k,i,j,v in reversed(undo):
            data[k][i,j]=v


if __name__=="__main__":
    os.umask(0o077)
    series,extremes,upro,path=map(Path,sys.argv[1:])
    parent=snap.destination(path.parent)
    target=parent/path.name
    require(not target.exists() and not target.is_symlink(),"Choose a fresh path")
    with TemporaryDirectory(dir=parent) as tmp:
        stage=Path(tmp)/"ledger"
        stage.mkdir()
        build(series,extremes,upro,stage)
        stage.rename(target)
