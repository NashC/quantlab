"""Scan fixed discovery trials without ranking their returns."""
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, fingerprint, leg, schedule


def matched(path, snapshot):
    groups = defaultdict(set)
    with path.open() as f:
        for row in csv.DictReader(f):
            if row["snapshot"]!=snapshot:
                raise ValueError("Readiness scan uses a different snapshot")
            if row["status"]=="complete":
                key = tuple(row[k] for k in ("market","asset","currency","year","frequency"))
                groups[key].add(row["rule"])
    return [(*key,sorted(rules)) for key,rules in sorted(groups.items()) if len(rules)>=2]


def scan(root, out, *, sensitivity=False, review=None, supplements=None, combined=None, issuer=None, span=1, gap_file=None):
    if gap_file is not None and (span!=5 or issuer is None):
        raise ValueError("Gap sensitivity needs the five-year issuer baseline")
    diagnostics=[]
    if type(span) is not int or span not in (1,2,3,5):
        raise ValueError("Unsupported continuous period")
    if span>1 and combined is None:
        raise ValueError("Use the combined baseline for continuous scans")
    if issuer is not None and combined is None:
        raise ValueError("Issuer overlay requires the combined baseline")
    if combined is not None and review is None:
        raise ValueError("Combined calendar marks require reviewed cash")
    meta = json.loads((root/"execution.json").read_text())
    stamp = fingerprint(root/"execution.json")
    checked(root/"gold.parquet", meta["signals"])
    out.mkdir(exist_ok=True, mode=0o700)
    demand = defaultdict(list)
    target = out/"trials.csv"
    if supplements is not None:
        from hashlib import sha256
        if review is not None or sensitivity or not supplements:
            raise ValueError("Isolate supplements")
        if set(supplements)-set(meta["markets"]) or not all(supplements.values()):
            raise ValueError("Empty or unknown supplement market")
        payload=sorted((m,k,i,r) for m,marks in supplements.items() for (k,i),r in marks.items())
        stamp+=":supplement:"+sha256(json.dumps(payload,allow_nan=False).encode()).hexdigest()
        target=out/"supplement_trials.csv"
    if review is not None:
        from quantlab import gold_reviewed
        if sensitivity:
            raise ValueError("Separate exploratory and reviewed scans")
        stamp = gold_reviewed.snapshot(stamp,review)
        target = out/"reviewed_trials.csv"
        if combined is not None:
            from quantlab import gold_combined
            stamp = gold_combined.snapshot(stamp, combined)
            target = out/"combined_trials.csv"
            if issuer is not None:
                from hashlib import sha256
                digest = fingerprint(issuer/"summary.json")
                if digest not in ("70170e8386c5061968ee6fe6b4d49e7c7d084088240ed9b22fa8d873eac54030","1ed946c7608bd4a3e1ed9291b80c6b3b2924d4e10805faf0808c3075b7bae8d4","a17bdc90236ee1ec9f80d74aa92629cebecd227805492f5c15216177a3668b4a","1393befefcf4e3455247eae6345cbbff73ee8e60085489547cb629ed9e319bf0"):
                    raise ValueError("Unreviewed issuer scan")
                checked(issuer/"summary.json",digest)
                evidence = json.loads((issuer/"summary.json").read_bytes())
                stamp = sha256((stamp+digest).encode()).hexdigest()
                target = out/"issuer_trials.csv"
    if span>1:
        target=out/(("issuer-" if issuer is not None else "")+f"continuous-{span}.csv")
    if gap_file is not None:
        from quantlab.gold_gap_replay import BASE, gaps
        if digest!="1393befefcf4e3455247eae6345cbbff73ee8e60085489547cb629ed9e319bf0":
            raise ValueError("Wrong issuer evidence for gap sensitivity")
        stamp=sha256((stamp+BASE+"cash-gap-v1").encode()).hexdigest()
        target=out/"cash-gap-scenario.csv"
    if sensitivity:
        target = out/"cash_sensitivity.csv"
        manifest = json.loads((out/"sensitivity.json").read_text())
        if manifest["parent"]!=stamp:
            raise ValueError("Wrong sensitivity snapshot")
        checked(out/"issuer_checks.csv",manifest["issuer"])
        checked(out/"sensitivity.parquet",manifest["sha256"])
        stamp += ":sensitivity:" + manifest["sha256"]
    with duckdb.connect(config={"threads":2}) as db, target.open("w") as file:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        writer = csv.writer(file)
        writer.writerow("market asset currency year frequency rule min_eligible status code day id cash_scenario snapshot".split())
        for market, scope in meta["markets"].items():
            path = root/(market+".parquet")
            checked(path, scope["sha256"])
            db.read_parquet(str(path)).create_view("tape",replace=True)
            options = {}
            if supplements is not None and market in supplements:
                marks=supplements[market]
                if any(type(i)!=int or type(k)!=int or type(r) not in (int,float)
                       or not 0<i<len(scope["days"]) or not -0.5<r<1
                       or i>scope["last"].get(str(k),-1) or
                       db.execute("select count(*) from tape where id=? and i=?",[k,i]).fetchone()[0]
                       for (k,i),r in marks.items()):
                    raise ValueError("Invalid or redundant supplement")
                options["mark_returns"]=marks
            if review is not None:
                options["mark_returns"],notes = gold_reviewed.reviewed(db,review,market,scope["days"])
                if combined is not None:
                    gold_combined.extend(db, combined, market, scope, options["mark_returns"], notes)
            if issuer is not None and market in evidence["markets"]:
                from quantlab.gold_expanded import signals
                for suffix in ("events","matched"):
                    name = f"{market}-{suffix}.csv"
                    checked(issuer/name,evidence["outputs"][name])
                db.read_parquet(str(review/"sensitivity.parquet")).create_view("cash",replace=True)
                _, extra = signals(db,issuer,market,scope["days"])
                if extra.keys() & options["mark_returns"].keys():
                    raise ValueError("Conflicting mark sources")
                options["mark_returns"].update(extra)
            if gap_file is not None:
                diagnostics.extend(gaps(db,scope,market,review,gap_file,options["mark_returns"]))
            if sensitivity:
                db.read_parquet(str(out/"sensitivity.parquet")).create_view("overlay_marks",replace=True)
                rows = db.execute("select id,i,ret from overlay_marks where market=?", [market]).fetchall()
                options["mark_returns"] = {(key,i):r for key,i,r in rows}
                if len(options["mark_returns"])!=len(rows):
                    raise ValueError("Duplicate sensitivity observation")
            days = scope["days"]
            for asset,currency,start,end,_ in scope["choices"]:
                group = defaultdict(list)
                for k,key,code,mom,vol in db.execute("""select k,id,code,momentum_63,volatility_63
                    from gold where market=? and asset_class=? and currency=? and cash_flag=''""",
                    [market,asset,currency]).fetchall():
                    group[k].append((key,code,mom,vol))
                for year in range(start,end+2-span):
                    p = dict(start=year,end=year+span-1,count=3,frequency="monthly",estimate=False)
                    months,stop = schedule(days,p)
                    chosen = {}
                    for rule,metric,sign in (("momentum_63",2,-1),("reversal_63",2,1),("volatility_63",3,1)):
                        chosen[rule] = {k:sorted([(r[0],r[1],len(group[k])) for r in
                            sorted(group[k],key=lambda r:(sign*r[metric],r[0]))[:3]]) for k in months}
                    ids = {item[0] for selections in chosen.values() for names in selections.values() for item in names}
                    bars = defaultdict(dict)
                    if ids:
                        for key,i,r,px in db.execute("""select id,i,ret,px from tape where i between ? and ?
                                and id in (select unnest(?))""",[months[0],stop,sorted(ids)]).fetchall():
                            bars[key][i] = (r,px)
                    for frequency in ("monthly","quarterly"):
                        p["frequency"] = frequency
                        fills,stop = schedule(days,p)
                        for rule,selected in chosen.items():
                            result = leg(selected,rule,p,scope,fills,stop,bars,{},**options)
                            bad = result.get("blocker",{})
                            used = result.get("used_marks", [])
                            for key,code,i in used:
                                demand[market,key,code,i].append(len(used))
                            alternate = ""
                            if not sensitivity and bad.get("kind")=="exit" and market=="US" and asset=="Common Stock":
                                alt = leg(selected,rule,dict(p,estimate=True),scope,fills,stop,bars,meta["estimates"])
                                alternate = alt.get("blocker",{}).get("kind","complete")
                            writer.writerow([market,asset,currency,year,frequency,rule,min(len(group[k]) for k in fills),
                                             bad.get("kind","complete"),bad.get("code"),bad.get("day"),bad.get("id"),
                                             alternate,stamp])
            file.flush()
        if gap_file is not None:
            with (out/"gap-review.csv").open("w") as report:
                review_writer=csv.writer(report)
                review_writer.writerow(["market","id","code","day","paths","status"])
                review_writer.writerows(diagnostics)
        if sensitivity:
            evidence_queue(db,out,demand)


def evidence_queue(db,out,demand):
    db.read_csv(str(out/"issuer_checks.csv"),header=True).create_view("issuer_checks")
    details = db.sql("""select m.market,m.id,m.i,m.ex_date::date,m.amount,m.receipt,
                       coalesce(c.result,'unverified')
                       from overlay_marks m left join issuer_checks c on m.market='US'
                       and m.id=c.id and m.ex_date=c.session""").fetchall()
    by_key = {(m,key,i):(day,amount,receipt,status)
              for m,key,i,day,amount,receipt,status in details}
    if len(by_key)!=len(details):
        raise ValueError("Ambiguous issuer evidence")
    rows = []
    for (market,key,code,i),counts in demand.items():
        rows.append((counts.count(1),len(counts),market,key,code,*by_key[market,key,i]))
    with (out/"evidence_priority.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow("sole_dependency trials market id code day amount receipt issuer_check".split())
        writer.writerows(sorted(rows, key=lambda row:(-row[0],-row[1],*row[2:])))


if __name__=="__main__":
    scan(*map(Path,sys.argv[1:]))
