"""Reconcile overlapping flags against frozen prices. Never change selection or eligibility."""
from math import prod, isfinite
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

import duckdb

from quantlab.etf_lab import endpoint_report
from quantlab.gold_distribution_grid import EVENTS, marks
from quantlab.gold_endpoint_accounts import check_inputs
from quantlab.gold_lab import checked
from quantlab.gold_return_repair import repair
from quantlab.gold_reviewed import PARENT,TAPE
from quantlab.historian import require


def route(reasons):
    if "action inventory unavailable" in reasons:
        return "missing inventory"
    if "adjusted return mismatch" in reasons:
        return "basis discrepancy"
    if "split review" in reasons:
        return "split evidence"
    return "extreme movement"


def split_check(before, after, ratio):
    if not before or not after or not ratio or ratio<=0 or not isfinite(ratio):
        return "insufficient"
    px,adj = before
    end,adjusted = after
    if not all(x and isfinite(x) and x>0 for x in (px,adj,end,adjusted)):
        return "insufficient"
    scale = (adjusted/adj)/(end/px)
    tests = [abs(scale-1)<=.001,abs(scale/ratio-1)<=.001,abs(scale*ratio-1)<=.001]
    if sum(tests)!=1:
        return "ambiguous" if any(tests) else "unexplained"
    return ["same price basis","ratio reflected","inverse ratio"][tests.index(True)]


def dividend_ratio(previous, close, amount, used):
    require(0<amount<previous and close>0 and abs((close+amount)/previous-1-used)<1e-10,
            "Unreconciled cash arithmetic")
    return (close/(previous-amount))/(1+used)


def cases(data):
    grouped=defaultdict(list)
    seen=set()
    for row in data["comparisons"]:
        pair=row["scenarios"]["endpoint"]
        plan=row["plan"]
        key=tuple(plan[k] for k in ("market","asset","currency","start"))
        require(key not in seen and len(pair)==2,"Ambiguous comparison")
        seen.add(key)
        if any("block" in a for a in pair):
            continue
        reasons=sorted(set().union(*(a["review"] for a in pair)))
        if reasons:
            grouped[row["plan"]["market"]].append((row,reasons))
    require(sum(map(len,grouped.values()))==75,"Review population changed")
    return grouped


def build(root,history,report,events,saved,out):
    data=endpoint_report(report)
    for file,digest in [(root/"execution.json",PARENT),(events,EVENTS),(saved,TAPE)]:
        checked(file,digest)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    records=[]
    links=[]
    splits={}
    split_returns={}
    discrepancies={}
    spikes={}
    diagnostics={}
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_csv(str(events),header=True).create_view("events")
        db.read_parquet(str(saved)).create_view("saved")
        folders=check_inputs(db,history)
        for market,group in sorted(cases(data).items()):
            scope=meta["markets"][market]
            days=scope["days"]
            index={day:i for i,day in enumerate(days)}
            checked(root/f"{market}.parquet",scope["sha256"])
            ids={k for r,_ in group for a in r["scenarios"]["endpoint"]
                 for q in a["path"] for k,_,_ in q["holdings"]}
            db.execute("create or replace temp table wanted as select unnest(?)::bigint id",[sorted(ids)])
            folder=folders.get(market,history/"breadth-v14")
            db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("bars",replace=True)
            db.read_parquet(str(root/f"{market}.parquet")).create_view("strict",replace=True)
            prices={(k,i):(px,adj) for k,i,px,adj in db.sql("""select id,i,px,adj from bars
                semi join wanted using(id) qualify count(*) over(partition by id,i)=1""").fetchall()}
            cash=marks(db,market,days)["archive"]
            amounts={(k,i):amount for k,i,amount in db.execute(
                "select id,i,amount from saved where market=?",[market]).fetchall() if (k,i) in cash}
            changes=cash.copy()
            if market in ("SW","LSE"):
                changes.update(repair(db,root,history,market,scope))
            changes.update({(k,i):r for k,i,r in db.sql("select id,i,ret from strict semi join wanted using(id)").fetchall()})
            actions=defaultdict(list)
            split_days=set()
            if market in folders:
                db.read_parquet(str(folder/"all_actions.parquet")).create_view("actions",replace=True)
                for k,day,ratio,n in db.sql("""select id,cast(ex_date as date),amount,events from actions semi join wanted using(id)
                    where kind='split' order by id,ex_date""").fetchall():
                    require(day is not None and (k,day) not in split_days and n==1,
                            "Ambiguous split event")
                    split_days.add((k,day))
                    actions[k].append((str(day),ratio))
            for row,reasons in group:
                p=row["plan"]
                daily=set()
                events_seen=set()
                differences={}
                for a in row["scenarios"]["endpoint"]:
                    for q in a["path"]:
                        start,end=q["start"],q["end"]
                        i,j=index[start],index[end]
                        for k,a_route,multiple in q["holdings"]:
                            if market in folders:
                                delta=prices[k,j][1]/prices[k,i][1]/multiple-1
                                if abs(delta)>.001:
                                    differences[k,start,end]=delta*10000
                                    # Compare both conventions only on archive-supplement sessions.
                                    alternative=multiple*prod(
                                        dividend_ratio(prices[k,t-1][0],prices[k,t][0],amounts[k,t],cash[k,t])
                                        for t in range(i+1,j+1) if (k,t) in cash)
                                    residual=(prices[k,j][1]/prices[k,i][1]/alternative-1)*10000
                                    discrepancies[market,k,start,end]=dict(
                                        archive_days=sum((k,t) in cash for t in range(i+1,j+1)),
                                        alternative_residual_bp=residual,
                                        route=a_route,adjusted_difference_bp=delta*10000,
                                        portfolio_multiple=multiple,
                                        split_count=sum(start<d<=end for d,_ in actions[k]),
                                        price_multiple=prices[k,j][0]/prices[k,i][0])
                            for day,ratio in actions[k]:
                                if start<day<=end:
                                    require(day in index and index[day]>0, "Off-session split")
                                    t=index[day]
                                    key=(market,k,day)
                                    splits[key]=split_check(prices.get((k,t-1)),prices.get((k,t)),ratio)
                                    used=changes.get((k,t))
                                    direct=prices[k,t][1]/prices[k,t-1][1] if splits[key]!="insufficient" else None
                                    split_returns[key]=dict(ratio=ratio,account_route=a_route,
                                        comparison="unavailable" if direct is None or used is None else
                                        "aligned" if abs(direct-1-used)<=.001 else "differs")
                                    events_seen.add(key)
                            for t in range(i+1,j+1):
                                ret=changes.get((k,t))
                                if ret is not None and abs(ret)>=.20:
                                    key=(market,k,days[t])
                                    spikes[key]=ret
                                    prior=prices.get((k,t-1))
                                    current=prices.get((k,t))
                                    after=changes.get((k,t+1)) if t<j else None
                                    adj_move=None
                                    if prior and current and prior[1] and current[1] and min(prior[1],current[1])>0:
                                        adj_move=current[1]/prior[1]-1
                                    diagnostics[key]=dict(
                                        basis="missing" if adj_move is None else
                                        "within 10 bp" if abs(adj_move-ret)<=.001 else "differs",
                                        reversal=after is not None and abs((1+ret)*(1+after)-1)<=.02,
                                        adjusted_move=adj_move)
                                    daily.add(key)
                for flag,found in [("extreme daily return",daily),("split review",events_seen),
                                   ("adjusted return mismatch",differences)]:
                    require((flag in reasons)==bool(found),"Flag reconstruction mismatch")
                links.append(dict(plan=p,spikes=sorted(daily),splits=sorted(events_seen),
                                  basis=[[market,*key] for key in sorted(differences)]))
                records.append(dict(market=market,year=p["start"],asset=p["asset"],currency=p["currency"],
                    queue=route(reasons),arithmetic_only=set(reasons)<=
                    {"split review","adjusted return mismatch"},flags=" | ".join(reasons),daily_events=len(daily),
                    split_events=len(events_seen),basis_intervals=len(differences),
                    max_abs_basis_bp=max(map(abs,differences.values()),default=None)))
        check_inputs(db,history)
    out.mkdir(mode=0o700)
    with (out/"cases.csv").open("x",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    summary=dict(release=PARENT,promotions=0,requests=len(records),queues=dict(Counter(r["queue"] for r in records)),
                 basis_intervals=len(discrepancies),within_1bp_after_convention_check=sum(abs(d["alternative_residual_bp"])<=1 for d in discrepancies.values()),
                 split_returns=dict(Counter(x["comparison"] for x in split_returns.values())),
                 split_checks=dict(Counter(splits.values())),distinct_daily_events=len(spikes),
                 daily_basis=dict(Counter(d["basis"] for d in diagnostics.values())),
                 next_session_reversals=sum(d["reversal"] for d in diagnostics.values()),
                 same_day_splits=len(spikes.keys() & splits.keys()))
    print(summary)
    with (out/"evidence.json").open("x") as f:
        json.dump(dict(summary=summary,case_evidence=links,spikes=[[*k,v,diagnostics[k]] for k,v in sorted(spikes.items())],
                       basis=[[*k,v] for k,v in sorted(discrepancies.items())],
                       splits=[[*k,v,split_returns[k]] for k,v in sorted(splits.items())]),f,allow_nan=False,indent=2)


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
