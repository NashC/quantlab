"""Pinned exploratory dividend marks. No change to signals or execution prices."""
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.historian import require

PATHS = "92a59e0ef88fb438e230dfafed8441840c20024ae3f16ae3a3201b4ffa4ece3d"
RELEASE = sha256((PARENT+PATHS+TAPE).encode()).hexdigest()


def inputs(folder, snapshot):
    require(snapshot==PARENT, "Silver requires the original strict execution release")
    paths=folder/"dividend-paths.json"
    saved=folder.parent.parent/"cash-reconciliation/sensitivity.parquet"
    require(paths.is_file() and saved.is_file(),"Silver evidence unavailable. Restore the dividend packet.")
    checked(paths,PATHS)
    checked(saved,TAPE)
    return paths,saved


@lru_cache(maxsize=2)
def _load(paths,saved,market,days):
    packet=json.loads(paths.read_bytes())
    require(packet["source"]==PARENT and packet["promotions"]==0,"Invalid Silver provenance")
    calendar={day:i for i,day in enumerate(days)}
    returns={}
    notes={}
    with duckdb.connect(config={"threads":2}) as db:
        rows=db.execute("""select id,i,ex_date::date,receipt,px,prior_px,amount,ret
            from read_parquet(?) where market=?
            qualify count(*) over(partition by id,i)=1""",[str(saved),market]).fetchall()
    prices={(k,i):(str(day),receipt,px,prev,cash,r) for k,i,day,receipt,px,prev,cash,r in rows}
    seen=set()
    for path in packet["paths"][market]:
        interval=(path["id"],path["start"],path["stop"])
        require(interval not in seen and path["start"] in calendar and path["stop"] in calendar,
                "Duplicate or off-calendar Silver interval")
        seen.add(interval)
        if path["level"]=="review":
            continue
        require(path["level"] in ("issuer","archive") and path["wealth"]>0 and
                not path["reasons"] and path["payments"], "Invalid Silver path")
        require((path["level"]=="issuer")==all(x[1]=="issuer" for x in path["payments"]),
                "Silver evidence label disagrees with its payments")
        for day,source,status,receipt in path["payments"]:
            require(day in calendar, "Off-calendar Silver payment")
            key=path["id"],calendar[day]
            require(key not in returns and status=="matched" and source in ("archive","issuer")
                    and path["start"]<day<path["stop"]<="2020-12-31" and key in prices,
                    "Ambiguous or unverified Silver payment")
            date,ref,px,prev,cash,r=prices[key]
            require((day,receipt)==(date,ref) and 0<cash<prev and px>0 and isfinite(r)
                    and abs((px+cash)/prev-1-r)<1e-10,"Dividend receipt mismatch")
            returns[key]=r
            notes[key]=dict(id=key[0],day=day,amount=cash,source=source,receipt=receipt,
                            prior_close=prev,close=px,economic_return=r)
    return returns,notes


def supplemental(folder,snapshot,market,days):
    require(market in ("US","TO"), "Silver supports only US and Toronto listings")
    return _load(*inputs(folder,snapshot),market,tuple(days))

BRIDGES = "c60eb45aea0eb12eb670e20147d251093543c32367a328e377592f68ee72ccfb"
B3_RELEASE = sha256((PARENT+BRIDGES).encode()).hexdigest()


def exchange_marks(folder,snapshot,days,db):
    """Only full B3 chains with matching strict successor returns qualify."""
    from quantlab.gold_repair_impact import bridges, load
    require(snapshot==PARENT,"Different exchange release")
    packet=load(folder/"chains.json",BRIDGES)
    from math import isclose, prod
    anchors={(k,i):(px,r) for k,i,px,r in db.sql("select id,i,px,ret from tape").fetchall()}
    tape={key:r for key,(_,r) in anchors.items()}
    overlay=bridges(days,tape,packet)
    for row in packet["paths"]:
        if not row["candidate"]:
            continue
        for chain in row["chains"]:
            start=days.index(chain["start"])
            stop=days.index(chain["end"])+1
            before=anchors[row["id"],start-1][0]
            after=anchors[row["id"],stop][0]
            require(row["fill"]<days[start] and before>0 and after>0 and
                    isclose(prod(1+r for r in chain["moves"]),after/before,rel_tol=1e-8),
                    "B3 holding chain disagrees with strict price anchors")
    notes={(k,i):dict(id=k,day=days[i],economic_return=r,source="B3",kind="exchange")
           for (k,i),r in overlay.items()}
    return overlay,notes

INTERNATIONAL = "c4488a148dd2521d8b102e061588bf2a855005e871f398684933d44e4a4fb8ad"
WORLD_RELEASE = sha256((PARENT+INTERNATIONAL+TAPE).encode()).hexdigest()


def international_inputs(folder,snapshot):
    require(snapshot==PARENT,"International dividends require the original execution release")
    paths=folder/"dividend-expansion73.json"
    saved=folder.parent.parent/"cash-reconciliation/sensitivity.parquet"
    require(paths.is_file() and saved.is_file(),"Restore international dividend evidence")
    checked(paths,INTERNATIONAL)
    checked(saved,TAPE)
    return paths,saved


@lru_cache(maxsize=2)
def international_counts(paths):
    packet=json.loads(paths.read_bytes())
    require(packet["source"]==PARENT and packet["promotions"]==0,"Unexpected dividend source")
    counts={m:sum(x["level"] in ("archive","issuer") for x in rows)
            for m,rows in packet["paths"].items()}
    require(len(counts)==23 and sum(counts.values())==557,"Unexpected international release")
    return {m:n for m,n in counts.items() if n}


def international(folder,snapshot,market,days):
    paths,saved=international_inputs(folder,snapshot)
    require(market in international_counts(paths),"No supported dividend paths for this market")
    return _load(paths,saved,market,tuple(days))
