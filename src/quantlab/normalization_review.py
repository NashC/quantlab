"""Verify EODHD normalization rejects against original compressed receipts, without rounding."""
from collections import Counter, defaultdict
from contextlib import closing
import csv
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import duckdb
from quantlab import historian as h, world_database as world, world_quality
from quantlab import world_trade_dates as dates, quality_snapshot as snap
from quantlab.codec import json_bytes
from quantlab.world_clean_dataset import CONFIG

PIN="5d6130e6f0e988292652278e3e3b0415f05556cf9811e3cb307600f13eedb35d"
FIELDS={"eod":("open","high","low","close","adjusted_close","volume"),
        "div":("unadjustedValue","value")}
ERRORS=(KeyError,TypeError,ValueError,InvalidOperation)


def frozen(db,source):
    h.require(snap.sha(source/"summary.json")==PIN,"Wrong split report")
    report=json.loads((source/"summary.json").read_bytes())
    cp=report["checkpoint"]
    vintage,schema,screen,n,*_=db.execute("SELECT * FROM checkpoint").fetchone()
    h.require((vintage,schema,screen)==(cp["vintage"],cp["schema"],cp["screen_version"])
        and n>=cp["responses"] and world_quality.receipt_lineage(db,through=cp["responses"])[0]
        ==cp["receipt_lineage_sha256"],"Different receipt history")
    return cp["responses"]


def diagnose(kind,row):
    try:
        world.normalized(kind,row)
    except ERRORS:
        pass
    else:
        raise ValueError("Row no longer rejected")
    if not isinstance(row,dict):
        return "invalid_row","",False
    if kind=="div" and not isinstance(row.get("currency"),str):
        return "missing_currency","currency",False
    failed=[]
    fixed=row.copy()
    for field in FIELDS.get(kind,()):
        if field=="value" and row.get(field) is None:
            continue
        try:
            world.numeric(row[field])
        except ERRORS:
            failed.append(field)
            fixed[field]=1
    try:
        world.normalized(kind,fixed)
    except ERRORS:
        return "other_invalid","|".join(failed),False
    numbers=[]
    for k in failed:
        try:
            v=Decimal(str(row[k]))
            if not v.is_finite():
                raise ValueError
            numbers.append(v)
        except ERRORS:
            return "invalid_number","|".join(failed),False
    if any(v.adjusted()>=22 for v in numbers):
        return "integer_overflow","|".join(failed),False
    if not numbers or any(v.as_tuple().exponent>=-16 for v in numbers):
        return "other_numeric","|".join(failed),False
    usable=False
    if kind=="eod":
        o,hi,lo,c,a,v=(Decimal(str(row[k])) for k in FIELDS[kind])
        usable=0<lo<=min(o,c)<=max(o,c)<=hi and v>0 and a>0
    return "excess_scale","|".join(failed),usable


def run(source,root):
    with duckdb.connect(str(dates.DEFAULT_DATABASE),read_only=True,config=CONFIG) as db:
        db.begin()
        n=frozen(db,source)
        batches=db.execute("""SELECT id,job,kind,sha256,source_rows,list(ordinal ORDER BY ordinal)
            FROM receipts JOIN rejects USING(id) WHERE id<=? GROUP BY ALL ORDER BY id""",[n]).fetchall()
    tally=defaultdict(Counter)
    fields=Counter()
    codes=defaultdict(set)
    with closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as db, (root/"rejects.csv").open("x",newline="") as f:
        w=csv.writer(f)
        w.writerow(["id","job","ordinal","session","reason","fields","valid_positive_bar","source_sha256"])
        with (root/"precision.jsonl").open("xb") as side:
            for rid,job,kind,sha,num,indices in batches:
                blob,pin=db.execute("SELECT original_zlib,sha256 FROM responses WHERE rowid=? AND job=?",
                                    (rid,job)).fetchone()
                h.require(pin==sha and len(set(indices))==len(indices),"Receipt drift")
                rows=h.original(blob,sha)
                h.require(len(rows)==num,"Row count mismatch")
                for i in indices:
                    row=rows[i]
                    reason,bad,positive=diagnose(kind,row)
                    tally[kind][reason]+=1
                    fields[kind+"."+bad]+=1
                    codes[kind].add(job)
                    tally[kind]["positive_bars"]+=int(positive)
                    w.writerow([rid,job,i,row.get("date") if isinstance(row,dict) else None,
                                reason,bad,positive,sha])
                    if reason=="excess_scale":
                        side.write(json_bytes(dict(job=job,ordinal=i,source=sha,row=row)))
    h.require(sum(len(b[-1]) for b in batches if b[2]=="eod")==103692,"Wrong EOD population")
    summary=dict(parent=PIN,by_kind=tally,fields=fields,receipts={k:len(v) for k,v in codes.items()},
                 certified=False,files={f.name:snap.sha(f) for f in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(summary))
    print(summary)


def publish(out,build):
    os.umask(0o077)
    parent=snap.destination(out.parent)
    target=parent/out.name
    h.require(not target.exists() and not target.is_symlink(),"Choose a fresh destination")
    with TemporaryDirectory(dir=parent) as tmp:
        stage=Path(tmp)/"report"
        stage.mkdir()
        build(stage)
        stage.rename(target)


if __name__=="__main__":
    source,out=map(Path,sys.argv[1:])
    publish(out,lambda stage:run(source,stage))
