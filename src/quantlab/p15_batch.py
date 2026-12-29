"""Offline annual Gold grid. The protected release and trial ledger are never modified."""
from collections import defaultdict, Counter
from datetime import date
from hashlib import sha256
from itertools import combinations
import json
from math import sqrt, isfinite
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import duckdb
import numpy as np

from quantlab import gold_lab, gold_weights
from quantlab.gold_lab import checked, fingerprint, leg, schedule, validate
from quantlab.gold_silver import PARENT
from quantlab.historian import require

RULES = ("momentum_63","reversal_63","volatility_63","inverse_volatility","risk_parity","equal")
PAIRS = tuple(combinations(RULES,2))
CAPS = (1,3,5,10)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",",":"), allow_nan=False).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


def account(days, packet, bp):
    """Fund each target after transaction costs on the actual net trades."""
    require(type(bp) in (float,int) and 0<=bp<=100 and len(days)>1
            and days==sorted(set(days)) and days[-1]<="2020-12-31"
            and days[0] in packet["orders"] and set(packet["orders"])<=set(days)
            and not packet.get("events"), "Invalid account scope")
    held = {}
    nav = peak = 1.
    turnover = drawdown = fees = 0.
    returns = []
    for i,day in enumerate(days):
        prior = nav
        if i:
            require(all(isfinite(packet["values"][k][i]) and packet["values"][k][i]>-1
                        for k in held), "Invalid holding return")
            held = {k:x*(1+packet["values"][k][i]) for k,x in held.items()}
            nav = sum(held.values())
        if day in packet["orders"]:
            order = packet["orders"][day]
            weights = order["weights"]
            require(set(weights)==set(order["ids"]) and min(weights.values())>0
                    and abs(sum(weights.values())-1)<1e-10, "Invalid target allocation")
            keys = sorted(weights.keys() | held.keys())
            lo,hi = 0.,nav
            for _ in range(48):
                after = (lo+hi)/2
                volume = sum(abs(held.get(k,0)-weights.get(k,0)*after) for k in keys)
                if after+bp/10000*volume > nav:
                    hi = after
                else:
                    lo = after
            require(abs(after+bp/10000*volume-nav)<1e-9 and after>0, "Unfunded rebalance")
            if held:
                turnover += volume/(2*nav)
            fees += bp/10000*volume
            held = {k:w*after for k,w in weights.items()}
            nav = after
        peak = max(nav,peak)
        drawdown = max(drawdown,1-nav/peak)
        returns.append(nav/prior-1)
    years = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days/365.25
    mean = sum(returns)/len(returns)
    return dict(nav=nav,fees=fees,drawdown=drawdown,turnover=turnover/years,
                volatility=sqrt(sum((x-mean)**2 for x in returns)*252/(len(returns)-1)))


def select(pool, rule, cap):
    require(rule in RULES and type(cap) is int and cap in CAPS, "Unsupported rule or cap")
    if rule in gold_lab.BROAD:
        chosen = pool
    else:
        def score(x):
            key,_,mom,vol = x
            return (vol if rule=="volatility_63" else -mom if rule=="momentum_63" else mom,key)
        chosen = sorted(pool,key=score)[:cap]
    return [(k,code,len(pool)) for k,code,_,_ in sorted(chosen)]


def simulate(p,scope,pools,bars,rule,fills,end,evidence=None):
    selected = {i:select(pools[i],rule,p["count"]) for i in fills}
    weights = {}
    for i,names in selected.items():
        if not names:
            continue
        keys = [k for k,_,_ in names]
        if rule in gold_lab.RISK:
            if len(keys)>50:
                return dict(reason="Risk window exceeds 50 listings")
            try:
                history = [[bars[k][j][0] for j in range(i-63,i)] for k in keys]
            except KeyError:
                return dict(reason="Incomplete trailing risk window")
            try:
                w = gold_weights.allocate(history,rule)
            except ValueError as exc:
                return dict(reason=str(exc))
        else:
            w = [1/len(keys)]*len(keys)
        weights[i] = dict(zip(map(str,keys),w,strict=True))
    packet = leg(selected,rule,p,scope,fills,end,bars,{},weights)
    used = []
    if "reason" in packet and evidence and packet["blocker"]["kind"]=="mark":
        marks,notes = evidence
        packet = leg(selected,rule,dict(p,tier="silver"),scope,fills,end,bars,{},weights,mark_returns=marks)
        used = [notes[k,i] for k,_,i in packet.get("used_marks",[])]
    if "reason" in packet:
        return dict(reason=packet["reason"],used=used)
    days = scope["days"][fills[0]:end+1]
    signature = digest([[day,sorted((k,round(v,12)) for k,v in order["weights"].items())]
                        for day,order in sorted(packet["orders"].items())])
    return dict(key=signature,account=account(days,packet,p["bp"]),used=used)


def combine(plan,a,b):
    reasons = [f"{rule} · {side['reason']}" for rule,side in
               ((plan["rule"],a),(plan["control"],b)) if "reason" in side]
    if reasons:
        return dict(plan=plan,tier="blocked",reason=" | ".join(reasons),accounts=[],
                    same=False,duplicate=False)
    # The same two weighted paths in reverse order count once.
    key = digest([plan["market"],plan["asset"],plan["currency"],plan["bp"],plan["end"],
                  sorted((a["key"],b["key"]))])
    return dict(plan=plan,tier="gold",reason="",accounts=[a["account"],b["account"]],
                same=a["key"]==b["key"],key=key,duplicate=False)


def market_rows(db,meta,m,scope,evidence=None):
    result = []
    days = scope["days"]
    for asset,currency,first,last,_ in scope["choices"]:
        for year in range(max(2011,first),min(last,2020)+1):
            p = dict(market=m,asset=asset,currency=currency,start=year,end=year,frequency="monthly",
                     count=3,bp=5,unique=True,members=False,estimate=False,symbols="")
            monthly,end = schedule(days,p)
            pools = defaultdict(list)
            for i,k,code,mom,vol,signal,fill in db.execute("""select k,id,code,momentum_63,volatility_63,signal,fill
                    from gold where market=? and asset_class=? and currency=? and k in (select unnest(?))
                    and cash_flag='' and isin_lines=1 order by k,id""",[m,asset,currency,monthly]).fetchall():
                require(str(signal)==days[i-1] and str(fill)==days[i],"Signal timing")
                pools[i].append((k,code,mom,vol))
            ids = sorted({x[0] for group in pools.values() for x in group})
            bars = defaultdict(dict)
            if ids:
                cursor = db.execute("""select id,i,ret,px from tape where i between ? and ?
                         and id in (select unnest(?))""",[monthly[0]-63,end,ids])
                while chunk := cursor.fetchmany(20000):
                    for k,i,r,px in chunk:
                        require(i not in bars[k],"Duplicate tape observation")
                        bars[k][i] = (r,px)
            for freq in ("monthly","quarterly"):
                p["frequency"] = freq
                fills,end = schedule(days,p)
                broad = {r:simulate(p,scope,pools,bars,r,fills,end,evidence) for r in RULES if r in gold_lab.BROAD}
                for cap in CAPS:
                    p["count"] = cap
                    legs = dict(broad)
                    for r in RULES:
                        if r not in broad:
                            legs[r] = simulate(p,scope,pools,bars,r,fills,end,evidence)
                    for rule,control in PAIRS:
                        # Broad portfolios do not depend on a position cap.
                        if rule in broad and control in broad and cap != 3:
                            continue
                        plan = dict(p,rule=rule,control=control)
                        validate(plan,meta)
                        row = combine(plan,legs[rule],legs[control])
                        if evidence:
                            row["payments"] = [legs[r].get("used",[]) for r in (rule,control)]
                        result.append(row)
    return result


def run(root,cache,out):
    begin = monotonic()
    checked(root/"execution.json",PARENT)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    engine = digest([PARENT,duckdb.__version__,np.__version__,
                     *[fingerprint(Path(f)) for f in (__file__,gold_lab.__file__,gold_weights.__file__)]])
    folder = cache/engine
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    require(not folder.is_symlink() and not folder.stat().st_mode & 0o077,"Private cache required")
    rows = []
    hits = 0
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        for m,scope in sorted(meta["markets"].items()):
            checked(root/f"{m}.parquet",scope["sha256"])
            path = folder/f"{m}.json"
            require(not path.is_symlink(), "Unexpected cache link")
            if path.exists():
                cached = json.loads(path.read_bytes())
                batch = cached["rows"]
                require(cached["digest"]==digest([engine,m,batch]),"Cache mismatch")
                hits += 1
            else:
                db.read_parquet(str(root/f"{m}.parquet")).create_view("tape",replace=True)
                batch = market_rows(db,meta,m,scope)
                with TemporaryDirectory(dir=folder) as d:
                    tmp = Path(d)/"result"
                    tmp.write_bytes(encode(dict(rows=batch,digest=digest([engine,m,batch]))))
                    try:
                        path.hardlink_to(tmp)
                    except FileExistsError:
                        require(not path.is_symlink() and path.read_bytes()==tmp.read_bytes(),
                                "Concurrent cache disagreement")
            print(m,len(batch),flush=True)
            rows.extend(batch)
    seen = set()
    for r in rows:
        r["plan_id"] = digest([engine,r["plan"]])
        if r["tier"]=="gold" and not r["same"]:
            r["duplicate"] = r["key"] in seen
            seen.add(r["key"])
    require(len(rows)==len({digest(r["plan"]) for r in rows})==50388,"Unexpected grid")
    counts = dict(Counter("blocked" if r["tier"]=="blocked" else "same" if r["same"]
                        else "duplicate" if r["duplicate"] else "distinct" for r in rows))
    with out.open("xb") as stream:
        stream.write(encode(dict(snapshot=PARENT,engine=engine,rows=rows,counts=counts)))
    print(counts,"cache hits",hits,"seconds",round(monotonic()-begin,3))


if __name__=="__main__":
    os.umask(0o077)
    run(*map(Path,sys.argv[1:]))
