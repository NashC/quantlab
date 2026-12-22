"""Evaluate an immutable research snapshot. Reproduction is separate from certification."""
import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from quantlab import quality_overlap, quality_snapshot as snapshots
from quantlab.codec import digest,json_bytes
from quantlab.explore_variants import _folder
from quantlab.historian import require

FIELDS = ("price","dividends","splits")


def field_state(field):
    if not field:
        return "missing"
    if field["conflicts"]:
        return "conflict"
    if (field["complete"] and not any(field.get(key) for key in
            ("provisional","unverified_events","missing_archive","missing_reference","off_calendar"))
            and field["expected"]>0 and field.get("covered_sessions",field["checked"])==field["expected"]
            and 0<=field["checked"]==field["matched"]<=field["expected"]):
        return "matched"
    return "partial" if field["checked"] or field.get("covered_sessions") else "missing"


def classify(identity,states,history,independent,settled,mandate):
    if identity not in {"directory_only","alias_evidence","issuer_reviewed"} or "conflict" in states:
        return "Quarantine"
    if len(states)!=3 or set(states)!={"matched"} or not independent:
        return "Bronze"
    if history and settled and mandate and identity in {"issuer_reviewed","alias_evidence"}:
        return "Gold"
    return "Silver"


def inputs(source,work):
    paths = [source/f for f in snapshots.INPUTS]+[work/f for f in snapshots.OUTPUTS[:4]]
    hashes = {p.name:snapshots.sha(p) for p in paths}
    info = {p.stem:json.loads(p.read_bytes()) for p in paths if p.suffix==".json"}
    for stem in ("exposure-study","attribution","eligibility-2021-25","replay"):
        require(info[stem]["sqlite_sha256"]==hashes[stem+".sqlite"],"Damaged "+stem)
    for stem in ("source-check","survivorship-audit"):
        ob = info[stem]
        require(ob["report_sha256"]==digest(json_bytes({k:v for k,v in ob.items() if k!="report_sha256"})),
                "Report mismatch "+stem)
    base = info["baseline"]
    require(base["inventory_sha256"]==hashes["inventory.sqlite"] and base["projection_verified"]
            and base["proof_state"]=="matched" and base["database_state"]=="caught_up","Inventory not verified")
    require(all(x["checkpoint"]==base["checkpoint"] for x in info.values()),"Mixed checkpoints")
    require(info["replay"]==info["exposure-study"],"Replay differs")
    return info,hashes


def attach(db,path,name):
    db.execute("ATTACH DATABASE ? AS "+name,(path.resolve().as_uri()+"?mode=ro&immutable=1",))
    require(db.execute("PRAGMA "+name+".integrity_check").fetchall()==[("ok",)],"Corrupt "+name)
    (result,) = db.execute("SELECT report FROM "+name+".metadata").fetchall()
    return json.loads(result[0])


def assess(db,source,work):
    reports,hashes = inputs(source,work)
    base = reports["baseline"]
    cross = reports["source-check"]
    db.execute("PRAGMA trusted_schema=OFF")
    reg = attach(db,source/"registry.sqlite","reg")
    life = attach(db,source/"lifecycle.sqlite","life")
    replay = attach(db,work/"replay.sqlite","runs")
    require(all(r["checkpoint"]==base["checkpoint"] and r["catalog"]==reg["catalog"]
                for r in (reg,life,replay)) and reg["exposure"]==hashes["replay.sqlite"]
            and reg["eligibility"]==hashes["eligibility-2021-25.sqlite"]
            and reg["attribution"]==hashes["attribution.sqlite"]
            and all(life["inputs"][s]==hashes[s+".sqlite"] for s in
                    ("eligibility-2021-25","attribution","exposure-study")),"Foreign evidence")
    require(replay=={k:v for k,v in reports["replay"].items() if k!="sqlite_sha256"}
            and reports["survivorship-audit"]["report_sha256"]==reports["attribution"]["audit"]
            ==reports["eligibility-2021-25"]["audit"]
            and reports["eligibility-2021-25"]["history"]==reg["history"]
            and replay["prior_sha256"]==digest(json_bytes(reports["attribution"]))
            and all(reports[s]["catalog"]==reg["catalog"] for s in
                    ("attribution","survivorship-audit","eligibility-2021-25")),"Inconsistent report lineage")
    require(db.execute("PRAGMA reg.foreign_key_check").fetchall()==[],"Orphaned registry links")
    db.executescript("""
    CREATE TABLE instruments(code TEXT PRIMARY KEY,security_id TEXT,name TEXT,population TEXT,
        identity TEXT,price TEXT,dividends TEXT,splits TEXT,grade TEXT,targets INTEGER,
        history_verified INTEGER,exit_status TEXT,mandate TEXT);
    CREATE TABLE issues(code TEXT,field TEXT,detail TEXT,PRIMARY KEY(code,field,detail)) WITHOUT ROWID;
    CREATE TABLE comparisons(code TEXT,field TEXT,session TEXT,evidence TEXT);
    CREATE TABLE strategy(name TEXT,start_year INTEGER,targets INTEGER,quarantined INTEGER,
        assumption_count INTEGER,gold INTEGER,certified INTEGER,reason TEXT,PRIMARY KEY(name,start_year));
    INSERT INTO issues SELECT code,'identity',reason FROM reg.exceptions;
    """)
    counts = dict(db.execute("SELECT code,count(*) FROM runs.targets GROUP BY code"))
    exits = dict(db.execute("SELECT code,status FROM life.settlement"))
    rows = db.execute("""SELECT l.code,l.security_id,l.name,l.population,l.identity_status,
                      l.history_verified,e.review FROM reg.listings l JOIN reg.exposure e USING(code)""").fetchall()
    require(len(rows)==reg["listings"]==sum(r["addresses"] for r in base["us_etfs"])
            and set(counts)<={r[0] for r in rows},"Incomplete directory")
    for code,sid,name,pop,identity,history,review in rows:
        fund = cross["funds"].get(code,{})
        states = [field_state(fund.get(field)) for field in FIELDS]
        issues = []
        for field,state in zip(FIELDS,states):
            if state!="matched":
                issues.append((field,state))
            for item in fund.get(field,{}).get("conflicts",[]):
                db.execute("INSERT INTO comparisons VALUES(?,?,?,?)",
                           (code,field,item["date"],json.dumps(item,sort_keys=True)))
        if not history:
            issues.append(("membership","no_complete_dated_history"))
        if not cross["upstream_independence_verified"]:
            issues.append(("sources","independence_unverified"))
        exit_status = exits.get(code,"no_reviewed_exit")
        if code in exits:
            issues.append(("exit",exit_status))
        # A snapshot review and an absent exit are insufficient positive evidence.
        issues.append(("mandate","continuous_history_unverified"))
        grade = classify(identity,states,history,cross["upstream_independence_verified"],
                         settled=False,mandate=False)
        db.execute("INSERT INTO instruments VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (code,sid,name,pop,identity,*states,grade,counts.get(code,0),history,exit_status,review))
        db.executemany("INSERT INTO issues VALUES(?,?,?)",((code,k,v) for k,v in issues))
    review = quality_overlap.build(db,replay)
    for year,results in replay["results"].items():
        totals = db.execute("""SELECT t.scenario,count(*),sum(i.grade='Quarantine'),sum(t.basis='assumed'),
            sum(i.grade='Gold'),count(distinct t.planned) FROM runs.targets t JOIN instruments i USING(code)
            WHERE t.planned>=? GROUP BY t.scenario""",(year+"-01-01",)).fetchall()
        require({r[0] for r in totals}==set(results) and all(r[-1]==(2026-int(year))*12 for r in totals),
                "Incomplete strategy replay")
        for scenario,n,q,a,g,_ in totals:
            passed = bool(g==n and life["historical_eligibility_verified"] and
                          reg["history_verified"] and cross["certified"] and not a)
            db.execute("INSERT INTO strategy VALUES(?,?,?,?,?,?,?,?)",
                       (scenario,int(year),n,q,a,g,int(passed),"" if passed else "historical_evidence_incomplete"))
    def tally(sql):
        return dict(db.execute(sql))
    grades = tally("SELECT grade,count(*) FROM instruments GROUP BY grade")
    replayed,certified,exposed = db.execute("""SELECT count(*),sum(certified),sum(quarantined>0)
                                             FROM strategy""").fetchone()
    require(replayed==84,"Unexpected grid size")
    priority = db.execute("""SELECT code,coalesce(name,''),grade,identity,price,dividends,splits,targets,exit_status
        FROM instruments ORDER BY (targets>0) DESC,(grade='Quarantine') DESC,targets DESC,code""").fetchall()
    gaps = Counter(quality_overlap.severity(field,item) for fund in cross["funds"].values()
                   for field in FIELDS for item in fund[field]["conflicts"])
    require(sum(gaps.values())==
            sum(cross["summary"][field]["conflicts"] for field in FIELDS),"Source count mismatch")
    summary = dict(schema=2,overlap=review,differences=gaps,checkpoint=base["checkpoint"],inputs=hashes,inventory=base,
                   identity=reg["identity"],aliases=reg["aliases"],securities=reg["securities"],
                   lifecycle=life,source_checks=cross["summary"],grades=grades,
                   used=tally("SELECT grade,count(*) FROM instruments WHERE targets>0 GROUP BY grade"),
                   replayed=replayed,certified=certified,quarantine_runs=exposed,
                   historical_eligibility_verified=False,research_authorized=False)
    db.execute("CREATE TABLE metadata(report TEXT)")
    db.execute("INSERT INTO metadata VALUES(?)",(json_bytes(summary).decode(),))
    require(db.execute("SELECT count(*) FROM run_review").fetchone()[0]
            ==replayed,"Incomplete exposure review")
    return summary,priority


def render(db,summary,rows):
    payload = dict(rows=rows,summary=summary,
                   issues=db.execute("SELECT code,group_concat(reason,' · ') FROM reg.exceptions GROUP BY code").fetchall(),
                   detail=db.execute("""SELECT code,name,session,category,max(in_signal),
                       max(in_holding),max(at_mark) FROM overlap
                       GROUP BY name,code,field,session,category
                       ORDER BY max(at_mark) DESC,max(in_holding) DESC,session DESC,name""").fetchall(),
                   differences=db.execute("SELECT code,field,session,evidence FROM comparisons ORDER BY session").fetchall(),
                   runs=db.execute("""SELECT s.start_year,s.name,s.targets,s.quarantined,r.identity_targets,
                     r.signal_prices,r.holding_prices,r.mark_prices,r.holding_actions,r.small_dividends,
                     r.unfilled,s.assumption_count,s.certified FROM strategy s
                     JOIN run_review r USING(name,start_year) ORDER BY 1,2""").fetchall())
    template = Path(__file__).with_name("quality_release.html").read_text()
    return template.replace("__DATA__",json.dumps(payload,ensure_ascii=True).replace("<","\\u003c"))


def build(source,work):
    _folder(source)
    _folder(work)
    with TemporaryDirectory(dir=work) as tmp:
        path = Path(tmp)/"qualification.sqlite"
        path.touch(mode=0o600)
        with closing(sqlite3.connect(path,uri=True)) as db:
            with db:
                summary,rows = assess(db,source,work)
                html = render(db,summary,rows)
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"Damaged qualification")
        (path.parent/"dashboard.html").write_text(html)
        summary.update(qualification_sha256=snapshots.sha(path),dashboard_sha256=snapshots.sha(path.parent/"dashboard.html"))
        (path.parent/"summary.json").write_bytes(json_bytes(summary))
        for p in path.parent.iterdir():
            p.chmod(0o600)
            require(not (work/p.name).exists(),"Choose a new output folder")
        for p in path.parent.iterdir():
            os.link(p,work/p.name)
    return summary


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("work",type=Path)
    args = parser.parse_args()
    print(json_bytes(build(args.source,args.work)).decode(),end="")
