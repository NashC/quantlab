"""Versioned return-only research hypotheses. Source marks and cash are immutable."""
from contextlib import closing,contextmanager
import csv
import json
import math
from pathlib import Path
import sys

import duckdb

from quantlab.discrepancy_causes import RETURNS
from quantlab.normalization_review import dates,h,json_bytes,publish,snap
from quantlab.qualified_replay import checked,require
from quantlab.split_sensitivity import CASES
from quantlab.tvix_scale import verify as verify_scale

PARENT="f9a265f565c524eea1540fdc694fa930d0737d461a6ba79bc943f7ea1efc84d5"
DIVISORS={(code,day):k for code,day,k in CASES}
DIVISORS["TVIX","2019-12-02"]=100
REFERENCE={"TVIX":("TVIXF",),"EPV":("VGK","FEZ"),"ZSL":("AGQ","SLV"),
           "YANG":("FXI","YINN"),"DZZ":("GLL","DGP","GLD")}


def read(folder,pin):
    meta=checked(folder,pin)
    require(meta["parent"]==PARENT and meta["returns"]==RETURNS and meta["version"]==1
            and not meta["certified"] and not meta["applied"],"Unexpected ledger")
    rows=json.loads((folder/"events.json").read_bytes())
    entries=[row for row in rows if row["scope"]=="hypothetical"]
    require(len(rows)==7 and len(entries)==len(DIVISORS)
            and {(r["code"],r["session"]):r["divisor"] for r in entries}==DIVISORS,
            "Wrong proposal set")
    return entries


def close(a,b):
    return math.isclose(a,b,rel_tol=1e-11,abs_tol=1e-12)


@contextmanager
def checkout(data,days,codes,entries):
    """Use only on a private panel. Divide gross growth once. Restore on any exit."""
    undo=[]
    seen=set()
    try:
        for r in entries:
            key=(r["code"],r["session"])
            k=r["divisor"]
            require(key not in seen and key in DIVISORS and DIVISORS[key]==k and
                    r["scope"]=="hypothetical" and not r["approved"],"Invalid or duplicate hypothesis")
            seen.add(key)
            j=codes.index(key[0])
            i=days.index(key[1])
            require(i>0 and days[i-1]==r["previous_session"] and
                    close(data["close"][i-1,j],r["previous_close"]) and
                    close(data["close"][i,j],r["close_price"]) and
                    bool(data["event"][i-1,j])==(key[0]=="TVIX"),"Changed source marks")
            for name in ("ret","discount","vendor"):
                cell=data[name]
                old=cell[i-1,j]
                expected=r["vendor"] if name=="vendor" else r["economic"]
                require(close(old,expected) and abs((1+old)/k-1)<.15,"Unexpected original factor")
                undo.append((cell,i-1,j,old))
                cell[i-1,j]=(1+old)/k-1
            undo.append((data["event"],i-1,j,data["event"][i-1,j]))
            data["event"][i-1,j]=True
        yield data
    finally:
        for cell,i,j,old in reversed(undo):
            cell[i,j]=old


def source(base,codes):
    result={}
    receipts={}
    with duckdb.connect() as db, closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as raw:
        db.read_parquet(str(base/"canonical-v3/feeds.parquet")).create_view("feeds")
        feeds=db.execute("""SELECT code,id,price_hash,div_id,div_hash,split_id,split_hash
                            FROM feeds WHERE market='US' AND code IN (SELECT unnest(?))""",
                         [sorted(codes)]).fetchall()
        require(len(feeds)==len(codes),"Missing EODHD feeds")
        for code,*fields in feeds:
            result[code]={}
            for kind,rid,pin in zip(("eod","div","splits"),fields[::2],fields[1::2]):
                job,blob=raw.execute("SELECT job,original_zlib FROM responses WHERE rowid=?",[rid]).fetchone()
                require(job==kind+" US "+code,"Different address")
                receipts[job]=pin
                rows=json.loads(h.inflate(blob,pin))
                if kind=="eod":
                    result[code][kind]={r["date"]:r for r in rows}
                    require(len(rows)==len(result[code][kind]),"Duplicate session")
                else:
                    result[code][kind]=rows
    return result,receipts


def inspect(feed,day):
    bars=feed["eod"]
    previous=max(d for d in bars if d<day)
    p,r=bars[previous],bars[day]
    require(p["volume"]>0 and r["volume"]>0 and p["close"]>0 and
            0<r["low"]<=min(r["close"],r["open"])<=max(r["close"],r["open"])<=r["high"],
            "Unusable event pair")
    require(not any(a["date"]==day for a in feed["div"]),"Unexpected dividend")
    terms=[a["split"] for a in feed["splits"] if a["date"]==day]
    require(terms in ([],["1.000000/10.000000"]),"Unexpected event")
    factor=.1 if terms else 1
    return dict(previous_session=previous,previous_close=p["close"],close_price=r["close"],
                day_open=r["open"],day_high=r["high"],day_low=r["low"],
                previous_volume=p["volume"],volume=r["volume"],share_factor=factor,
                economic=r["close"]*factor/p["close"]-1,
                vendor=r["adjusted_close"]/p["adjusted_close"]-1)


def build(base,root):
    checked(base/"driver-audit-v1",PARENT)
    verify_scale(base)
    feeds,receipts=source(base,set(REFERENCE).union(*REFERENCE.values()))
    rows=[]
    with (base/"driver-audit-v1/events.csv").open() as stream:
        for event in csv.DictReader(stream):
            code,day=event["code"],event["session"]
            v=inspect(feeds[code],day)
            require(all(close(v[k],float(event[k])) for k in ("economic","vendor","previous_close","close_price")),
                    "Changed event")
            refs={name:inspect(feeds[name],day) for name in REFERENCE[code]}
            require(all(r["previous_session"]==v["previous_session"] for r in refs.values()),
                    "Asynchronous comparison")
            k=DIVISORS.get((code,day))
            proposed=(v["economic"]+1)/k-1 if k else None
            if code=="TVIX":
                finding="price_scale_discontinuity"
                require(close(proposed,refs["TVIXF"]["economic"]),"Peer mismatch")
            elif code in ("EPV","ZSL"):
                finding="unposted_split_candidate"
                proxy="VGK" if code=="EPV" else "SLV"
                require(v["share_factor"]==1 and abs(proposed+2*refs[proxy]["economic"])<.02
                        and abs(v["day_open"]/v["previous_close"]/k-1)<.10,"Weak proxy fit")
            elif code=="YANG":
                finding="retain_peer_supported_shock"
                require(abs(v["economic"]+3*refs["FXI"]["economic"])<.02 and
                        abs(v["economic"]+refs["YINN"]["economic"])<.02,"Changed shock")
            else:
                finding="retain_unresolved_dislocation"
            rows.append(dict(code=code,session=day,scope="hypothetical" if k else "hold",
                             divisor=k,proposed_return=proposed,finding=finding,
                             approved=False,comparisons=refs,**v))
    require(len(rows)==7 and sum(r["divisor"] is not None for r in rows)==5,"Event scope drift")
    (root/"events.json").write_bytes(json_bytes(rows))
    (root/"receipts.json").write_bytes(json_bytes(receipts))
    meta=dict(version=1,parent=PARENT,returns=RETURNS,receipts=len(receipts),proposed=5,held=2,
              applied=0,certified=False,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(meta))
    print(meta,snap.sha(root/"summary.json"))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda root:build(base,root))
