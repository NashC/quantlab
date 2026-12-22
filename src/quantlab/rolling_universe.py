"""Reconstruct a retrospective monthly universe using only trailing market observations."""
import argparse
from bisect import bisect_left
from collections import Counter
from datetime import date
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

import numpy as np

from quantlab import archive_catalog, archive_engine, archive_matrix, archive_qualification
from quantlab import archive_sensitivity, mandate_history, world_trade_dates as dates
from quantlab.archive_exits import blocked, linkage, register
from quantlab.explore_variants import _folder
from quantlab.codec import digest, json_bytes
from quantlab.explore_eligibility import _split
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.historian import require


def extract(db, days, codes, *, liquidity=False):
    shape = (len(days),len(codes))
    count = np.zeros(shape,dtype=np.int32)
    close, adj = np.full(shape,np.nan), np.full(shape,np.nan)
    dollars = np.full(shape,np.nan) if liquidity else None
    valid = np.zeros(shape,bool)
    cursor = db.execute("""
        WITH names AS (SELECT unnest(?) AS code, generate_subscripts(?,1)-1 AS i),
             calendar AS (SELECT unnest(?)::DATE AS session, generate_subscripts(?,1)-1 AS j)
        SELECT i::INTEGER AS i, j::INTEGER AS j, p.close_price::DOUBLE AS raw,
               p.adjusted_close::DOUBLE AS adjusted, p.volume::DOUBLE AS shares,
               coalesce(p.low > 0 AND p.low <= p.open_price AND p.low <= p.close_price
                 AND p.high >= p.open_price AND p.high >= p.close_price
                 AND p.adjusted_close > 0 AND p.volume > 0, false) AS ok
        FROM receipts r JOIN names USING(code) JOIN prices p USING(id)
        JOIN calendar USING(session) WHERE r.market='US' AND r.kind='eod'
    """,[codes,codes,days,days])
    while True:
        chunk = cursor.fetch_df_chunk(64)
        if not len(chunk):
            break
        ix = (chunk.j.to_numpy(),chunk.i.to_numpy())
        np.add.at(count,ix,1)
        valid[ix] = chunk.ok
        close[ix] = chunk.raw
        adj[ix] = chunk.adjusted
        if liquidity:
            dollars[ix] = chunk.raw * chunk.shares
    valid &= count==1
    close[~valid] = np.nan
    adj[~valid] = np.nan
    positions = {code:i for i,code in enumerate(codes)}
    actions = {}
    for table, fields in (("distributions","original_amount,currency"),("splits","terms,NULL")):
        records = db.execute(f"""
            SELECT r.code,a.ex_date::VARCHAR,{fields} FROM receipts r JOIN {table} a USING(id)
            WHERE r.market='US' AND r.code IN (SELECT unnest(?))
              AND a.ex_date > ? AND a.ex_date <= ?
        """,[codes,days[0],days[-1]]).fetchall()
        for code,day,value,unit in records:
            j = bisect_left(days,day)
            key = j,positions[code]
            try:
                require(key not in actions and days[j]==day, "Unresolved event date")
                if table=="splits":
                    actions[key] = (0.,float(_split(value)))
                else:
                    require(unit=="USD" and value is not None and value>0,"Invalid distribution")
                    actions[key] = (float(value),1.)
            except (ArithmeticError,ValueError,TypeError):
                actions[key] = (np.nan,np.nan)
    gross = close[1:]/close[:-1]
    vendor = adj[1:]/adj[:-1]
    backward = gross.copy()
    event = np.zeros(gross.shape,bool)
    for (j,i),(cash,ratio) in actions.items():
        event[j-1,i] = True
        basis = close[j-1,i]/ratio
        gross[j-1,i] = (close[j,i]+cash)/basis if basis>cash else np.nan
        backward[j-1,i] = close[j,i]/(basis-cash) if basis>cash else np.nan
    result = dict(event=event,adj=adj,close=close,ret=gross-1,discount=backward-1,vendor=vendor-1,observed=count>0)
    if liquidity:
        dollars[~valid] = np.nan
        result["dollars"] = dollars[1:]
    return result


def inputs(root, receipt, database, quality):
    packet,base,plan,original = archive_sensitivity.load(root,receipt)
    with archive_catalog.verified_snapshot(database,quality) as (db,(checkpoint,rows)):
        require(packet["source"]==dict(checkpoint=checkpoint,pin=None),"Different source")
        codes = [r["code"] for r in rows]
        require(len(codes)==len(set(codes)) and set(codes)=={r["code"] for r in packet["instruments"]},
                "Different or ambiguous directory")
        data = extract(db,packet["days"],codes)
    return packet["days"],rows,plan,base,original,data


def eligible(data, fill, width):
    """A trailing price/action proxy only. No population, final-session or fill-bar test."""
    require(fill > width > 0, "Incomplete warmup")
    section = slice(fill-width-1,fill-1)
    economic = data["ret"][section]
    candidates = np.flatnonzero((np.isfinite(economic) & (economic > -1)).all(axis=0))
    vendor = data["vendor"][section][:,candidates]
    index = np.cumprod(1+vendor,axis=0)
    ok = np.zeros(len(candidates),bool)
    for kind in ("ret","discount"):
        path = data[kind][section][:,candidates]
        ok |= ((np.abs(path-vendor)<=.0001).all(axis=0) &
               (np.abs(np.cumprod(1+path,axis=0)-index)<=.0001).all(axis=0))
    return candidates[ok]


def schedule(days,codes,data,spec,allowed=None,events=None,avoid=False):
    entry = days.index(archive_engine.rotation_dates.entry(spec))
    require(codes==sorted(set(codes)) and spec["frequency"]=="monthly" and spec["top_n"]>0,
            "Expected monthly top-N momentum and sorted directory")
    width = spec["lookback"]
    result = {}
    for i in range(entry,len(days)):
        if days[i][:7]==days[i-1][:7]:
            continue
        ids = eligible(data,i,width)
        if allowed is not None:
            ids = ids[allowed[ids]]
        if events:
            ids = np.array([j for j in ids if codes[j] not in events or not
                            blocked(events[codes[j]],days[i-1],days[i],avoid)],dtype=int)
        require(len(ids)>=spec["top_n"], "Insufficient candidates at "+days[i])
        score = np.log1p(data["ret"][i-width-1:i-1][:,ids]).sum(axis=0)
        order = np.argsort(-score.round(12),kind="stable")
        result[i] = (ids,ids[order[:spec["top_n"]]])
    return result


def growth(data,j,start,end, *, max_gap=1):
    """Permit a missing interior mark only between agreeing, action-free endpoints."""
    returns = data["ret"][start:end,j]
    gaps = np.flatnonzero(~np.isfinite(returns))
    if not len(gaps):
        return float(np.prod(1+returns)),False
    a,b = start+int(gaps[0]),start+int(gaps[-1])+1
    raw = data["close"][b,j]/data["close"][a,j]
    adj = data["adj"][b,j]/data["adj"][a,j]
    require(1 < b-a <= max_gap+1 and not data["event"][a:b,j].any() and abs(raw-adj)<=.0001,
            "Unresolved holding interval")
    return float(np.prod(1+returns[:a-start])*raw*np.prod(1+returns[b-start:])),True


def trade(marked,cash,weights,rate):
    gross = float(marked.sum()+cash)
    net = gross
    for _ in range(12):
        traded = float(np.abs(weights*net-marked).sum())
        net = gross-rate*traded
    positions = weights*net
    reserve = (1-float(weights.sum()))*net
    require(net>0 and reserve>=-gross*1e-12 and
            abs(gross-positions.sum()-reserve-rate*float(np.abs(positions-marked).sum()))<gross*1e-12,
            "Unbalanced trade")
    return positions,reserve,rate*traded,traded/gross


def replay(days,codes,data,picks,spec,events, *, ledger=None, max_gap=1, allocations=None, sales=None):
    marked = np.zeros(len(codes))
    cash = archive_engine._INITIAL
    cost = turnover = 0.
    log,exceptions = [],[]
    for (i,(_,selected)),stop in zip(picks.items(),list(picks)[1:]+[len(days)-1]):
        weights = np.zeros(len(codes))
        if allocations is not None:
            target = allocations[i]
            require(set(selected)==set(target) and len(selected)==len(target)
                    and all(0<v[0]<=1 for v in target.values())
                    and abs(sum(v[0] for v in target.values())-1)<1e-10,"Invalid targets")
        for j in selected:
            if np.isfinite(data["close"][i,j]):
                weights[j] = 1/spec["top_n"] if allocations is None else target[j][0]
            else:
                require(marked[j]==0,"Cannot price an existing position")
                exceptions.append([days[i],codes[j],"unfilled_cash"])
        marked,cash,fee,volume = trade(marked,cash,weights,spec["fee_bp"]/10000)
        cost += fee
        turnover += volume
        log.append([days[i],float(marked.sum()+cash),fee,volume])
        if ledger is not None:
            ledger.append((days[i],"fees",-fee))
        for j in np.flatnonzero(weights):
            basis = marked[j]
            e = events.get(codes[j])
            sale = (sales or {}).get(codes[j])
            if sale and days[i]<sale[1]<days[stop]:
                require(sale[0]<sale[1] and sale[1] in days,"Unannounced or invalid exit")
                factor,bridge = growth(data,j,i,days.index(sale[1]),max_gap=max_gap)
                value = basis*factor
                exit_fee = value*spec["fee_bp"]/10000
                cash += value-exit_fee
                marked[j] = 0
                cost += exit_fee
                turnover += value/log[-1][1]
                exceptions.append([sale[1],codes[j],"announced_sale"])
                if ledger is not None:
                    ledger.append((days[i],"fees",-exit_fee))
            elif e and e.first_blocked <= days[stop]:
                require(e.usd and e.terms_known and days[i]<e.first_blocked and max(e.terms_known,e.effective)<=days[stop],
                        "Unresolved settlement "+codes[j])
                last = bisect_left(days,e.first_blocked)-1
                require(not data["event"][last:bisect_left(days,e.effective),j].any(),
                        "Check for duplicate settlement")
                factor,bridge = growth(data,j,i,last)
                value = marked[j]*factor*float(e.usd)/data["close"][last,j]
                cash += value
                marked[j] = 0
                exceptions.append([e.effective,codes[j],"redeemed"])
            else:
                factor,bridge = growth(data,j,i,stop,max_gap=max_gap)
                marked[j] *= factor
                value = marked[j]
            if ledger is not None:
                ledger.append((days[i],codes[j],float(value-basis)))
            if bridge:
                exceptions.append([days[i],codes[j],"interior_gap"])
    end = float(marked.sum()+cash)
    values = np.array([archive_engine._INITIAL]+[r[1] for r in log]+[end])
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(log[0][0])).days
    require(np.isfinite(values).all() and values.min()>0,"Invalid portfolio")
    return dict(ending_wealth=end,cagr=(end/values[0])**(365.25/elapsed)-1,
                rebalance_drawdown=float((1-values/np.maximum.accumulate(values)).max()),
                cost=cost,turnover=turnover,exceptions=exceptions),log


def investigate(db,days,codes,data,directory,short,events,rolling):
    db.execute("""CREATE TABLE attrition(code TEXT PRIMARY KEY, last_observed TEXT,
        last_usable TEXT, trailing_unusable INTEGER, interior_bad_bars INTEGER,
        missing_isin INTEGER, same_isin_codes TEXT, evidence TEXT, picked INTEGER,
        qualified_months INTEGER, original_screen TEXT)""")
    groups,chosen = Counter(),Counter()
    eligible_count = Counter()
    for ids,pick in rolling.values():
        chosen.update(codes[j] for j in pick)
        eligible_count.update(codes[j] for j in ids)
    aliases = {}
    for name,r in directory.items():
        if r["isin"]:
            aliases.setdefault(r["isin"],set()).add(name)
    for code,r in short.items():
        j = codes.index(code)
        observed = np.flatnonzero(data["observed"][:,j])[-1]
        last = np.flatnonzero(np.isfinite(data["close"][:,j]))[-1]
        require(days[observed]==r["last_observed"] and days[last]==r["last_usable"],
                "Different price history for "+code)
        gaps = int(np.isnan(data["close"][:last,j]).sum())
        others = aliases.get(directory[code]["isin"],set())-{code}
        label = events[code].kind if code in events else "unresolved"
        groups[label] += 1
        db.execute("INSERT INTO attrition VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (code,days[observed],days[last],int(observed-last),gaps,r["missing_isin"],
                    ",".join(sorted(others)),label,chosen[code],eligible_count[code],
                    json.dumps(r["reasons"])))
    return dict(count=len(short),evidence=groups,selected={x:chosen[x] for x in short if chosen[x]},
                trailing_bad=db.execute("SELECT count(*) FROM attrition WHERE trailing_unusable>0").fetchone()[0],
                interior_bad=db.execute("SELECT count(*) FROM attrition WHERE interior_bad_bars>0").fetchone()[0])


def compare(db,days,rows,plan,base,original,data,folder,history,report,receipt,root=DEFAULT_ROOT):
    key = report["report_sha256"]
    require(digest(json_bytes({k:v for k,v in report.items() if k!="report_sha256"}))==key,
            "Audit digest mismatch")
    window = report["windows"]["2021"]
    spec = plan["settings"]
    audit_packet,audit_returns = archive_matrix._load(root/"archive-matrices",window["matrix"],plan["symbols"])
    require(audit_packet["days"]==days and audit_packet["symbols"]==plan["symbols"]
            and audit_packet["source"]==dict(checkpoint=report["checkpoint"],pin=None)
            and np.array_equal(audit_returns,base) and spec["end_year"]==2025,"Different matrix")
    meta,classified = archive_catalog._read(folder,report["catalog"])
    mandates,manifest = mandate_history._database(folder,history)
    try:
        require(meta["checkpoint"]==manifest["checkpoint"]==report["checkpoint"]
                and report["catalog"]==manifest["catalog"],"Mismatched sources")
        db.execute("""CREATE TABLE mandates(code TEXT, directory_isin TEXT, published TEXT,
            first_session TEXT, source_url TEXT, field TEXT, prior_json TEXT, new_json TEXT, status TEXT)""")
        db.executemany("INSERT INTO mandates VALUES(?,?,?,?,?,?,?,?,?)",mandates.execute("SELECT * FROM events"))
    finally:
        mandates.close()
    codes = [r["code"] for r in rows]
    directory = dict(zip(codes,rows))
    require(codes==[r["code"] for r in classified] and all(
        r["receipt_hash"]==c["receipt_hash"] and r["isin"]==c["isin"] for r,c in zip(rows,classified)),
        "Different catalog directory")
    db.execute("""CREATE TABLE instruments(code TEXT PRIMARY KEY,isin TEXT,receipt_hash TEXT,
        product TEXT, asset TEXT, direction TEXT, leverage TEXT, review TEXT, population TEXT)""")
    db.executemany("INSERT INTO instruments VALUES(?,?,?,?,?,?,?,?,?)",(
        tuple(r[k] for k in "code isin receipt_hash product asset direction leverage review population".split())
        for r in classified))
    db.execute("""CREATE TABLE events(code TEXT PRIMARY KEY, kind TEXT, published TEXT,
        first_blocked TEXT, effective TEXT, source TEXT, successor TEXT, cusip TEXT,
        terms_known TEXT, usd TEXT, ratio TEXT, terms_source TEXT, linkage TEXT)""")
    events = {}
    for e in register():
        status = linkage(e,directory)
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(*e,status))
        if status=="matched":
            events[e.code] = e
    short = {r["code"]:r for r in window["records"] if r["stage"]=="ends_early"}
    require(len(short)==187,"Recheck the frozen attrition cohort")
    counts = Counter(r["isin"] for r in rows if r["identities"]==1)
    mask = np.array([archive_qualification._blocked(dict(r,observed=len(days)),counts,days) is None
                     for r in rows])
    syntax = np.array([bool(re.fullmatch("[A-Z][A-Z0-9]{0,9}",s)) for s in codes])
    columns = np.array([codes.index(s) for s in plan["symbols"]])
    require(np.allclose(data["ret"][:,columns],base,atol=1e-12,rtol=0),"Fixed return mismatch")
    fixed = {i:(columns,columns[order[:spec["top_n"]]])
             for i,order in archive_sensitivity.ranks(days,base,spec).items()}
    db.execute("""CREATE TABLE membership(scenario TEXT, fill TEXT, prior TEXT, code TEXT,
        pick_rank INTEGER, PRIMARY KEY(scenario,fill,code)) WITHOUT ROWID""")
    db.execute("CREATE TABLE accounts(scenario TEXT,fill TEXT,wealth REAL,fees REAL,turnover REAL)")
    db.execute("""CREATE VIEW picked_mandates AS SELECT m.*,h.field,h.new_json,h.source_url,h.published,
        h.first_session FROM membership m JOIN mandates h USING(code) WHERE pick_rank IS NOT NULL
        AND h.published<=m.prior AND h.first_session<=m.fill""")
    opening = np.zeros(len(rows),bool)
    opening[eligible(data,min(fixed),spec["lookback"])] = True
    # Keep this separate from all snapshot classifications and identity rules.
    db.execute("""CREATE TABLE trailing_eligible(fill TEXT, prior TEXT, code TEXT,
        PRIMARY KEY(fill,code)) WITHOUT ROWID""")
    for i in fixed:
        db.executemany("INSERT INTO trailing_eligible VALUES(?,?,?)",
                       ((days[i],days[i-1],codes[j]) for j in eligible(data,i,spec["lookback"])))
    results = {}
    summary = dict(receipt=receipt,history=history,audit=key,checkpoint=meta["checkpoint"],
                   catalog=report["catalog"],retrospective=True,historical_eligibility_verified=False,
                   research_authorized=False,settings=spec,through=days[-1],scenarios=results)
    for name,allowed,avoid in [
            ("fixed",None,False),("rolling",mask,False),("avoid_announced",mask,True),
            ("opening_avoid_announced",mask & opening,True),("ticker_only",syntax,False),
            ("ex_post_remove_187",mask & np.array([s not in short for s in codes]),False)]:
        series = fixed if allowed is None else schedule(days,codes,data,spec,allowed,events,avoid)
        require(series.keys()==fixed.keys(),"Missing decision")
        metrics,log = replay(days,codes,data,series,spec,events if allowed is not None else {})
        if name=="fixed":
            for field in ("ending_wealth","cost","turnover","cagr"):
                require(abs(metrics[field]-original["accounts"]["strategy"][field])<1e-7,"Fixed mismatch")
            require(all(abs(original["wealth"]["strategy"][i-next(iter(fixed))]-row[1])<1e-7
                        for i,row in zip(series,log)),"Different fixed path")
        if name=="rolling":
            summary["attrition"] = investigate(db,days,codes,data,directory,short,events,series)
        db.executemany("INSERT INTO accounts VALUES(?,?,?,?,?)",((name,*row) for row in log))
        for i,(ids,pick) in series.items():
            ranks = {j:n+1 for n,j in enumerate(pick)}
            db.executemany("INSERT INTO membership VALUES(?,?,?,?,?)",
                           ((name,days[i],days[i-1],codes[j],ranks.get(j)) for j in ids))
        results[name] = dict(metrics,months=len(series),initial_size=len(next(iter(series.values()))[0]),
                             final_size=len(series[max(series)][0]),
                             changed_slots=sum(len(set(pick)-set(fixed[i][1])) for i,(_,pick) in series.items()),
                             delta_cagr_pp=100*(metrics["cagr"]-original["accounts"]["strategy"]["cagr"]))
    db.execute("CREATE TABLE metadata(report TEXT)")
    db.execute("INSERT INTO metadata VALUES(?)",(json_bytes(summary).decode(),))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt")
    parser.add_argument("folder",type=Path)
    parser.add_argument("history")
    parser.add_argument("audit",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--root",type=Path,default=DEFAULT_ROOT)
    parser.add_argument("--database",type=Path,default=dates.DEFAULT_DATABASE)
    parser.add_argument("--quality",type=Path,default=dates.DEFAULT_QUALITY)
    args = parser.parse_args()
    parent = _folder(args.output.parent)
    require(not args.output.exists(),"Choose a new output")
    audit = json.loads(args.audit.read_bytes())
    panel = inputs(args.root,args.receipt,args.database,args.quality)
    with TemporaryDirectory(dir=parent) as tmp:
        path = Path(tmp)/"audit.sqlite"
        path.touch(mode=0o600)
        db = sqlite3.connect(path)
        try:
            with db:
                summary = compare(db,*panel,args.folder,args.history,audit,args.receipt,args.root)
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"SQLite integrity failure")
        finally:
            db.close()
        summary["sqlite_sha256"] = digest(path.read_bytes())
        os.link(path,args.output)
    print(json_bytes(summary).decode(),end="")


if __name__=="__main__":
    main()
