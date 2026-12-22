"""A dated notice overlay and settlement audit for the frozen ETF study."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from quantlab import rotation_dates, stock_actions
from quantlab.codec import digest, json_bytes
from quantlab.explore_variants import _folder
from quantlab.historian import require

INPUTS = ("eligibility-2021-25", "attribution", "exposure-study")


def source(folder, stem):
    path = folder/(stem+".sqlite")
    spec = folder/(stem+".json")
    for f in (path,spec):
        require(f.is_file() and not f.is_symlink() and not f.stat().st_mode & 0o077,
                "Expected private input "+stem)
    meta = json.loads(spec.read_bytes())
    data = path.read_bytes()
    require(digest(data)==meta["sqlite_sha256"],"Changed SQLite file "+stem)
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(data)
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        saved, = db.execute("SELECT report FROM metadata").fetchall()
        require(json.loads(saved[0])=={k:v for k,v in meta.items() if k!="sqlite_sha256"}
                and meta["research_authorized"] is False,"Unmatched metadata "+stem)
        tables = {
            INPUTS[0]:("events","instruments","mandates","trailing_eligible","attrition"),
            INPUTS[1]:("outcomes",),
            INPUTS[2]:("listing_evidence","aliases","targets"),
        }[stem]
        values = {t:[dict(r) for r in db.execute("SELECT * FROM "+t)] for t in tables}
        if stem==INPUTS[0]:
            values["rolling"] = [dict(r) for r in db.execute(
                "SELECT fill,prior,code FROM membership WHERE scenario='rolling' AND pick_rank IS NOT NULL")]
    return meta,values


def decision(prior,fill,notices):
    """Date-only notices need a full day. Avoid announced wind-downs."""
    require(prior<fill,"Invalid signal")
    known = [n for n in notices if n[0]<prior]
    if not known:
        return "candidate","no_known_block",None,None
    published,stop,reason,source_url = max(known,key=lambda n:(n[1]<=fill,n[0]))
    return "excluded",reason if stop<=fill else "announced_"+reason,published,source_url


def collect_notices(values,attribution):
    notices = defaultdict(list)
    for e in values["events"]:
        if e["linkage"]=="matched":
            notices[e["code"]].append((e["published"],e["first_blocked"],e["kind"],e["source"]))
    for m in values["mandates"]:
        if m["status"] in ("wind_down","hold_execution"):
            notices[m["code"]].append((m["published"],m["first_session"],m["status"],m["source_url"]))
    for row in values["outcomes"]:
        details = json.loads(row["evidence"])
        if details.get("announced") and row["status"]!="check_identity":
            notices[row["code"]].append((details["announced"],details["distribution_or_termination"],
                                          "closure",row["source"]))
    for row in values["listing_evidence"]:
        if row["notice"]:
            notices[row["code"]].append((row["notice"],row["last_trade"],"closure",row["source"]))
    for s,(published,last,url) in attribution["notices"].items():
        notices[s].append((published,last or published,"delisting",url))
    return notices


def settlement_state(e,as_of):
    """A one-unit claim. Unknown and fractional consideration is withheld."""
    if e["published"]>as_of:
        return "unknown",None
    if e["linkage"]!="matched":
        return "identity_review",None
    if e["kind"] in ("rename","non_fund"):
        return e["kind"],None
    if e["effective"]>as_of:
        return "pending",None
    if e["kind"]=="merger":
        return "successor_review",None
    if not e["terms_known"] or e["terms_known"]>as_of or not e["usd"] or not e["terms_source"]:
        return "unpriced",None
    if e["kind"] not in ("call","liquidation") or e["terms_known"]>e["effective"]:
        return "payment_review",None
    event = dict(kind="delisting",security_id=e["code"],session=e["effective"],
                 settlement=e["effective"],known_on=e["terms_known"],cash_per_share=e["usd"],
                 evidence=e["terms_source"])
    ledger = stock_actions.apply_actions({e["code"]:1},0,[event],e["effective"])
    require(not ledger["positions"] and not ledger["receivables"],"Unit settlement mismatch")
    return "unit_cash",str(ledger["cash"])


def settlements(db,values,through):
    events = {r["code"]:r for r in values["events"]}
    outcomes = {r["code"]:r for r in values["outcomes"]}
    aliases = {r["old"]:r for r in values["aliases"]}
    require(outcomes.keys()=={r["code"] for r in values["attrition"]} and len(outcomes)==187,
            "Inconsistent early histories")
    db.execute("""CREATE TABLE settlement(code TEXT PRIMARY KEY,status TEXT,early_end INTEGER,
        effective TEXT,unit_cash TEXT,reported_rate TEXT,successor TEXT,source TEXT)""")
    for code in sorted(events.keys()|outcomes.keys()):
        result = outcomes.get(code,{})
        details = json.loads(result.get("evidence","{}"))
        cash = successor = None
        if code in events:
            event = events[code]
            status,cash = settlement_state(event,through)
            effective = event["effective"]
            successor = event["successor"] or None
            url = event["terms_source"] or event["source"]
        elif code in aliases:
            status,successor,url = "alias_review",aliases[code]["successor"],aliases[code]["source"]
            effective = None
        else:
            status,url = result["status"],result["source"]
            effective = details.get("distribution_or_termination")
        db.execute("INSERT INTO settlement VALUES(?,?,?,?,?,?,?,?)",
                   (code,status,int(bool(result)),effective,cash,result.get("final_rate"),successor,url))
    return events


def eligibility(db,values,attribution):
    days = rotation_dates.sessions(dict(start_year=2021,end_year=2025))
    calendar = {days[i]:(days[i-1],days[i-253]) for i in range(253,len(days))
                if days[i][:4]>="2021" and days[i][:7]!=days[i-1][:7]}
    require(len(calendar)==60,"Unexpected calendar")
    notices = collect_notices(values,attribution)
    starts = dict(attribution["listing_starts"])
    starts.update({r["code"]:(r["first_date"],r["source"]) for r in values["listing_evidence"]
                   if r["first_date"]})
    db.execute("""CREATE TABLE eligibility(fill TEXT,prior TEXT,code TEXT,status TEXT,reason TEXT,
        certified INTEGER CHECK(certified=0),published TEXT,source TEXT,
        PRIMARY KEY(fill,code)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE directory(code TEXT PRIMARY KEY,isin TEXT,review TEXT,listing_check TEXT)""")
    counts = Counter(r["isin"] for r in values["instruments"])
    for r in values["instruments"]:
        flag = "missing" if not r["isin"] else "duplicate" if counts[r["isin"]]>1 else "snapshot_only"
        db.execute("INSERT INTO directory VALUES(?,?,?,?)",(r["code"],r["isin"],r["review"],flag))
    for row in values["trailing_eligible"]:
        fill,code,prior = row["fill"],row["code"],row["prior"]
        require(fill in calendar and calendar[fill][0]==prior,"Unexpected trailing signal")
        status,reason,published,url = decision(prior,fill,notices.get(code,()))
        if status=="candidate" and code in starts:
            start,evidence = starts[code]
            if not start or start>calendar[fill][1]:
                status,reason,url = "unresolved","listing_continuity",evidence
        db.execute("INSERT INTO eligibility VALUES(?,?,?,?,?,0,?,?)",
                   (fill,prior,code,status,reason,published,url))
    require(db.execute("SELECT count(distinct fill) FROM eligibility").fetchone()[0]==60,
            "Missing candidate month")
    db.execute("""CREATE VIEW universe AS SELECT d.code,c.fill,c.prior,
        coalesce(e.status,'excluded') status,coalesce(e.reason,'failed_trailing_screen') reason,
        d.listing_check,0 certified FROM directory d CROSS JOIN
        (SELECT DISTINCT fill,prior FROM eligibility) c LEFT JOIN eligibility e
        ON e.code=d.code AND e.fill=c.fill""")


def audit(db,folder):
    values,meta = {},{}
    for name in INPUTS:
        meta[name],loaded = source(folder,name)
        values.update(loaded)
    base,attribution,exposure = [meta[n] for n in INPUTS]
    require(all(item["checkpoint"]==base["checkpoint"] and item["catalog"]==base["catalog"]
                for item in meta.values()) and base["audit"]==attribution["audit"]
            and exposure["prior_sha256"]==digest(json_bytes(attribution)),"Different source lineage")
    eligibility(db,values,attribution)
    events = settlements(db,values,base["through"])
    db.execute("""CREATE TABLE holdings(scenario TEXT,fill TEXT,code TEXT,through TEXT,
        status TEXT,unit_cash TEXT,PRIMARY KEY(scenario,fill,code)) WITHOUT ROWID""")
    fills = defaultdict(set)
    rows = values["targets"]
    misses = {(d,s) for d,s,why in base["scenarios"]["rolling"]["exceptions"] if why=="unfilled_cash"}
    rows.extend(dict(scenario="rolling",fill=r["fill"],code=r["code"],
                     filled=int((r["fill"],r["code"]) not in misses)) for r in values["rolling"])
    for r in rows:
        fills[r["scenario"]].add(r["fill"])
    stops = {}
    for scenario,dates in fills.items():
        ordered = sorted(dates)
        stops[scenario] = dict(zip(ordered,ordered[1:]+[base["through"]]))
    sales = {s:{(d,c) for d,c,why in v["exceptions"] if why=="announced_sale"}
             for s,v in exposure["results"]["2011"].items()}
    totals = Counter()
    for r in rows:
        name,day,code = r["scenario"],r["fill"],r["code"]
        stop = stops[name][day]
        e = events.get(code)
        cash = None
        status = "no_recorded_event"
        if not r["filled"]:
            status = "unfilled"
        elif any(c==code and day<=d<stop for d,c in sales.get(name,())):
            status = "sale_before_exit"
        elif e and e["first_blocked"]<=stop:
            if day>=e["first_blocked"]:
                status = "entry_review"
            else:
                status,cash = settlement_state(e,stop)
        totals[status]+=1
        db.execute("INSERT INTO holdings VALUES(?,?,?,?,?,?)",(name,day,code,stop,status,cash))
    report = dict(schema=1,checkpoint=base["checkpoint"],catalog=base["catalog"],
                  inputs={k:v["sqlite_sha256"] for k,v in meta.items()},
                  historical_eligibility_verified=False,research_authorized=False,
                  months=60,certified=0,holdings=totals,
                  eligibility=dict(db.execute("SELECT status,count(*) FROM eligibility GROUP BY status")),
                  early_ends=dict(db.execute("SELECT status,count(*) FROM settlement WHERE early_end GROUP BY status")))
    db.execute("CREATE TABLE metadata(report TEXT)")
    db.execute("INSERT INTO metadata VALUES(?)",(json_bytes(report).decode(),))
    return report


def build(folder,output):
    parent = _folder(output.parent)
    require(not output.exists(),"Choose a new output")
    with TemporaryDirectory(dir=parent) as tmp:
        path = Path(tmp)/"lifecycle.sqlite"
        path.touch(mode=0o600)
        with closing(sqlite3.connect(path)) as db:
            with db:
                summary = audit(db,folder)
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"SQLite integrity failure")
        summary["sqlite_sha256"] = digest(path.read_bytes())
        os.link(path,output)
    return summary


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    print(json_bytes(build(args.folder,args.output)).decode(),end="")
