"""Build a private, immutable, checkpoint-bound ETF security and mandate registry."""
import argparse
from collections import defaultdict
from contextlib import ExitStack, closing
from datetime import date
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

from quantlab import archive_catalog, mandate_history
from quantlab.codec import digest, json_bytes
from quantlab.explore_inputs import _read
from quantlab.explore_variants import _folder
from quantlab.historian import require

NAMESPACE = UUID("1598861a-8561-4b18-b3b7-8e52568f8f5a")
# Document date, first affected session and date precision. Source URLs in exposure-study.
DATES = {
    "ACWF": ("2022-12-29","2023-03-01","approximate"),
    "IRBO": ("2024-06-12","2024-08-12","approximate"),
    "JKH": ("2021-03-22","2021-03-22","dated"),
    "JKI": ("2021-03-22","2021-03-22","dated"),
    "FLQE": ("2022-05-27","2022-08-01","approximate"),
    "IGN": ("2023-10-20",None,"undated"),
    "PZD": ("2021-03-05","2021-03-25","dated"),
    "DRW": ("2022-02-07","2022-04-20","approximate"),
    **{s:("2023-06-22","2023-08-28","dated") for s in "PWC PBS DEF EWMC PSJ PXQ PLW".split()},
}
CONFLICTS = {
    "AAPB":"Apple mandate vs Tilray directory name",
    "GOOL":"GraniteShares mandate vs Leverage Shares directory",
    "TIER":"ticker reused between REIT and ETF",
    "GET":"non-fund ADS",
}


def valid_isin(value):
    if not value or not re.fullmatch("[A-Z]{2}[A-Z0-9]{9}[0-9]",value):
        return False
    digits = "".join(str(int(ch,36)) for ch in value)
    return sum(sum(divmod(int(c)*(1+k%2),10)) for k,c in enumerate(digits[::-1]))%10==0


def identities(rows,pairs,issues):
    grouped = defaultdict(set)
    for row in rows:
        grouped[row["isin"]].add(row["code"])
    linked = {frozenset(p) for p in pairs}
    for r in rows:
        s,isin = r["code"],r["isin"]
        reasons = issues[s]
        if not valid_isin(isin):
            reasons.add("invalid_isin" if isin else "missing_isin")
        elif len(grouped[isin])>1 and frozenset(grouped[isin]) not in linked:
            reasons.add("unresolved_duplicate")
        if r["identities"]!=1:
            reasons.add("ambiguous_listing")
        if r["review"] in ("identity_mismatch","reorganization_review"):
            reasons.add(r["review"])
        if s in CONFLICTS:
            reasons.add(CONFLICTS[s])
    for r in rows:
        s,isin = r["code"],r["isin"]
        lid = str(uuid5(NAMESPACE,f"listing:{r['receipt_hash']}:{r['ordinal']}"))
        if issues[s]:
            status,sid = "quarantine","pending-"+lid
        else:
            status = ("alias_evidence" if len(grouped[isin])>1 else
                      "issuer_reviewed" if r["review"]=="issuer_review" else "directory_only")
            sid = str(uuid5(NAMESPACE,"security:ISIN:"+isin))
        yield s,sid,status,lid


def artifact(folder,name,stack):
    meta = json.loads(_read(folder/(name+".json"),4<<20))
    raw = _read(folder/(name+".sqlite"),128<<20)
    require(digest(raw)==meta.get("sqlite_sha256"),"Source hash mismatch "+name)
    db = stack.enter_context(closing(sqlite3.connect(":memory:")))
    db.deserialize(raw)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    (row,) = db.execute("SELECT report FROM metadata").fetchall()
    require(json.loads(row[0])=={k:v for k,v in meta.items() if k!="sqlite_sha256"}
            and meta["research_authorized"] is False,"Source metadata mismatch")
    return db,meta


def schema(db):
    db.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE securities(security_id TEXT PRIMARY KEY,isin TEXT,identity_status TEXT NOT NULL);
    CREATE TABLE listings(code TEXT PRIMARY KEY,security_id TEXT NOT NULL REFERENCES securities,
        isin TEXT,name TEXT,venue TEXT,population TEXT,received TEXT,identity_status TEXT,
        history_verified INTEGER NOT NULL CHECK(history_verified=0),listing_id TEXT UNIQUE,
        receipt_hash TEXT,ordinal INTEGER,currency TEXT);
    CREATE INDEX listing_security ON listings(security_id);
    CREATE INDEX listing_isin ON listings(isin);
    CREATE TABLE aliases(old TEXT PRIMARY KEY,successor TEXT,security_id TEXT REFERENCES securities,
        effective TEXT,published TEXT,source TEXT,status TEXT);
    CREATE TABLE mandates(code TEXT REFERENCES listings,security_id TEXT REFERENCES securities,
        published TEXT,effective TEXT,source TEXT,field TEXT,prior_json TEXT,new_json TEXT,
        status TEXT,PRIMARY KEY(code,field,effective,published));
    CREATE TABLE exposure(code TEXT PRIMARY KEY REFERENCES listings,security_id TEXT REFERENCES securities,
        family TEXT,objective REAL,product TEXT,asset TEXT,direction TEXT,leverage TEXT,strategy TEXT,
        review TEXT,evidence TEXT,change_json TEXT);
    CREATE TABLE exceptions(code TEXT,reason TEXT,PRIMARY KEY(code,reason));
    CREATE TABLE outcomes(code TEXT PRIMARY KEY,last_usable TEXT,status TEXT,final_rate TEXT,source TEXT,evidence TEXT);
    CREATE TABLE lifecycle(code TEXT PRIMARY KEY,kind TEXT,published TEXT,effective TEXT,linkage TEXT,evidence TEXT);
    CREATE TABLE listing_evidence(code TEXT PRIMARY KEY,first_date TEXT,notice TEXT,last_trade TEXT,source TEXT);
    CREATE TABLE metadata(report TEXT);
    """)


def populate(db,rows,history,elig,attr,exposure):
    schema(db)
    directory = {r["code"]:r for r in rows}
    require(len(directory)==len(rows),"Ambiguous ticker snapshot")
    issues = defaultdict(set)
    aliases = []
    for event in elig.execute("SELECT * FROM events ORDER BY code"):
        code = event["code"]
        db.execute("INSERT INTO lifecycle VALUES(?,?,?,?,?,?)",(code,event["kind"],event["published"],
                   event["effective"],event["linkage"],json.dumps(dict(event),sort_keys=True)))
        if event["linkage"]!="matched":
            issues[code].add(event["linkage"])
        if event["kind"]=="rename":
            aliases.append((code,event["successor"],event["published"],event["effective"],
                            event["source"],"dated" if event["linkage"]=="matched" else "blocked"))
    for old,new,isin,url in exposure.execute("SELECT * FROM aliases ORDER BY old"):
        require(old in DATES and directory[old]["isin"]==directory[new]["isin"]==isin,"Review alias evidence")
        published,effective,status = DATES[old]
        aliases.append((old,new,published,effective,url,status))
    for row in attr.execute("SELECT * FROM outcomes ORDER BY code"):
        if row["status"] in ("check_identity","check_final_bar"):
            issues[row["code"]].add(row["status"])
        db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?)",row)
    pairs = [(old,new) for old,new,_,_,_,status in aliases if status!="blocked"]
    ids = {}
    for code,sid,status,lid in identities(rows,pairs,issues):
        r = directory[code]
        ids[code] = sid
        db.execute("INSERT OR IGNORE INTO securities VALUES(?,?,?)",(sid,r["isin"],status))
        db.execute("INSERT INTO listings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (code,sid,r["isin"],r["name"],r["venue"],r["population"],r["received"],status,
                    0,lid,r["receipt_hash"],r["ordinal"],r["currency"]))
    for old,new,pub,eff,url,status in aliases:
        sid = ids.get(old)
        if not sid or sid!=ids.get(new):
            status,sid = "blocked",None
        db.execute("INSERT INTO aliases VALUES(?,?,?,?,?,?,?)",(old,new,sid,eff,pub,url,status))
    db.executemany("INSERT INTO exceptions VALUES(?,?)",
                   ((s,reason) for s in sorted(issues) for reason in sorted(issues[s])))
    signed = {}
    for s,isin,pub,eff,url,field,before,after,status in history.execute("SELECT * FROM events ORDER BY code,field,first_session,published"):
        require(directory[s]["isin"]==isin,"Historical identity mismatch")
        db.execute("INSERT INTO mandates VALUES(?,?,?,?,?,?,?,?,?)",
                   (s,ids[s],pub,eff,url,field,before,after,status))
        if field=="daily_target":
            signed[s] = [eff,abs(json.loads(before)),abs(json.loads(after)),url]
    for r in exposure.execute("SELECT * FROM exposure ORDER BY code"):
        s = r["code"]
        c = directory[s]
        require(all(c[k]==r[k] for k in ("isin","name","objective","review","evidence")),
                "Catalog conflict "+s)
        db.execute("INSERT INTO exposure VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (s,ids[s],r["family"],c["objective"],c["product"],c["asset"],c["direction"],
                    c["leverage"],c["strategy"],c["review"],c["evidence"],r["change_json"]))
        event = json.loads(r["change_json"])
        if s in signed:
            require(signed[s]==event,"Conflicting leverage data")
        elif event:
            eff,before,after,url = event
            pub = {"2024-01-22":"2023-11-21","2024-04-02":"2024-03-26"}[eff]
            db.execute("INSERT INTO mandates VALUES(?,?,?,?,?,?,?,?,?)",
                       (s,ids[s],pub,eff,url,"absolute_target",json.dumps(before),json.dumps(after),
                        "blocked" if issues[s] else "announced_approximate"))
    require(db.execute("SELECT count(*) FROM exposure").fetchone()[0]==len(rows),"Missing exposures")
    db.executemany("INSERT INTO listing_evidence VALUES(?,?,?,?,?)",
                   exposure.execute("SELECT * FROM listing_evidence ORDER BY code"))


def changes(db,sid,session,as_of):
    for day in (session,as_of):
        require(date.fromisoformat(day).isoformat()==day,"Invalid date")
    require(as_of<=session,"Knowledge after session")
    return list(db.execute("""SELECT m.field,m.effective,m.published,m.new_json,m.source,m.status
        FROM mandates m JOIN securities s USING(security_id)
        WHERE m.security_id=? AND s.identity_status!='quarantine' AND m.status!='blocked'
        AND m.published<? AND m.effective<=? ORDER BY effective,published,field""",(sid,as_of,session)))


def build(folder,studies,output):
    parent = _folder(output.parent)
    require(not output.exists(),"Use a new registry filename")
    with ExitStack() as stack:
        eligibility,em = artifact(_folder(studies),"eligibility-2021-25",stack)
        attr,am = artifact(studies,"attribution",stack)
        exposure,xm = artifact(studies,"exposure-study",stack)
        meta,rows = archive_catalog._read(folder,em["catalog"])
        history,hm = mandate_history._database(folder,em["history"])
        stack.enter_context(closing(history))
        require(all(m["catalog"]==em["catalog"] and m["checkpoint"]==meta["checkpoint"]
                    for m in (hm,em,am,xm)) and am["audit"]==em["audit"]
                and digest(json_bytes(am))==xm["prior_sha256"],"Inconsistent input lineage")
        path = Path(stack.enter_context(TemporaryDirectory(dir=parent)))/"registry.sqlite"
        path.touch(mode=0o600)
        with closing(sqlite3.connect(path)) as db:
            with db:
                populate(db,rows,history,eligibility,attr,exposure)
                report = dict(schema=1,catalog=em["catalog"],history=em["history"],checkpoint=meta["checkpoint"],
                              eligibility=em["sqlite_sha256"],attribution=am["sqlite_sha256"],
                              exposure=xm["sqlite_sha256"],history_verified=False,research_authorized=False,
                              listings=len(rows),securities=db.execute("SELECT count(*) FROM securities").fetchone()[0],
                              identity=dict(db.execute("SELECT identity_status,count(*) FROM listings GROUP BY 1")),
                              aliases=dict(db.execute("SELECT status,count(*) FROM aliases GROUP BY 1")),
                              mandates=dict(db.execute("SELECT field,count(*) FROM mandates GROUP BY 1")))
                db.execute("INSERT INTO metadata VALUES(?)",(json_bytes(report).decode(),))
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)] and
                    not db.execute("PRAGMA foreign_key_check").fetchall(),"Invalid registry")
        report["sqlite_sha256"] = digest(path.read_bytes())
        os.link(path,output)
        return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("folder","studies","output"):
        parser.add_argument(field,type=Path)
    print(json_bytes(build(**vars(parser.parse_args()))).decode(),end="")
