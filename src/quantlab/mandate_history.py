"""Dated changes, not a continuous mandate or security master. Dates use US sessions."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from quantlab import archive_catalog as catalog
from quantlab.codec import digest, json_bytes
from quantlab.explore_inputs import _read
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.explore_variants import _folder, _HASH
from quantlab.historian import require

SOURCES = {
    "direxion": "https://www.direxion.com/uploads/Direxion-Expedites-the-Change-in-Investment-Objectives-and-Strategies-of-Ten-Daily-Leveraged-and-Daily-Inverse-Leveraged-Funds.pdf#page=1",
    "proshares": "https://www.sec.gov/Archives/edgar/data/1415311/000119312518059052/d503117dex991.htm",
    "oil": "https://prod.proshares.com/press-releases/proshares-announces-benchmark-change-for-its-oil-etfs",
    "nuveen": "https://www.ssga.com/library-content/products/fund-docs/etfs/us/information-schedules/ap-notice/notice-to-aps-fund-name-and-benchmark-index-change-05-28-25.pdf#page=1",
    "gcc": "https://www.wisdomtree.com/us/media/investments/2020/gcc-final-12-22-20#page=1",
    "gcc_filing": "https://www.sec.gov/Archives/edgar/data/1350487/000121465922001881/g23222497.htm",
    "gbtc": "https://www.sec.gov/Archives/edgar/data/1588489/000119312524043678/d736998d10k.htm",
    "gbtc_notice": "https://www.globenewswire.com/en/news-release/2024/01/10/2807520/0/en/Grayscale-Investments-Receives-SEC-Approval-to-Uplist-Grayscale-Bitcoin-Trust-to-NYSE-Arca-as-Spot-Bitcoin-ETF.html",
    "cash": "https://www.direxion.com/uploads/RUSL-to-Eliminate-Exposure-Through-March-18-2022.pdf#page=1",
    "halt": "https://infomemo.theocc.com/infomemos?number=50205#page=1",
    "proceeds": "https://infomemo.theocc.com/infomemos?number=50204#page=1"
}
# Directory keys anchor the audit to a snapshot. They do not establish historical ISINs.
IDENTITIES = {
    "ERX":"US25460G6098", "ERY":"US25460G1792", "BRZU":"US25460G7088",
    "GUSH":"US25460G5009", "DRIP":"US25461H2830", "RUSL":"US25490K2731",
    "NUGT":"US25460G7815", "DUST":"US25461A1896", "JNUG":"US25460G8318",
    "JDST":"US25461A1714", "SVXY":"US74347W1302", "UVXY":"US74347Y8396",
    "UCO":"US74347W3209", "SCO":"US74347Y8628", "TFI":"US78468R7219",
    "SHM":"US78468R7391", "HYMB":"US78464A2841", "GCC":"US97717Y6831",
    "GBTC":"US3896371099",
}


def events():
    # published, first affected session, evidence, field, old / new, status
    for code in ("BRZU","RUSL","NUGT","DUST","JNUG","JDST","ERX","ERY","GUSH","DRIP"):
        sign = -1 if code in ("DUST","JDST","ERY","DRIP") else 1
        yield code,"2020-03-27","2020-04-01","direxion","daily_target",3*sign,2*sign,"announced"
    for code, old, new in (("SVXY",-1,-.5),("UVXY",2,1.5)):
        yield code,"2018-02-26","2018-02-28","proshares","daily_target",old,new,"announced"
    for code in ("UCO","SCO"):
        yield (code,"2020-09-09","2020-09-17","oil","benchmark","Bloomberg WTI Crude Oil Subindex",
               "Bloomberg Commodity Balanced WTI Crude Oil Index","announced")
    for code, old, new in (
        ("TFI","Bloomberg Municipal Managed Money 1-25 Years Index","ICE 1+ Year AMT-Free Broad Municipal Index"),
        ("SHM","Bloomberg Managed Money Municipal Short Term Index","ICE 1-5 Year AMT-Free Broad Municipal Index"),
        ("HYMB","Bloomberg Municipal Yield Index","ICE US Select High Yield Crossover Municipal Index"),
    ):
        yield code,"2025-05-28","2025-06-02","nuveen","benchmark",old,new,"announced"
    yield ("GCC","2020-12-22","2020-12-21","gcc","reorganization","Continuous Commodity Index Fund",
           "Enhanced Commodity Strategy Fund","hold_identity")
    yield "GBTC","2024-01-10","2024-01-11","gbtc_notice","venue","OTCQX","NYSE Arca","announced"
    yield "GBTC","2024-02-23","2024-01-11","gbtc","venue","OTCQX","NYSE Arca","confirmed"
    yield "RUSL","2022-03-03","2022-03-03","cash","exposure","Russia bull","cash","wind_down"
    yield "RUSL","2022-03-18","2022-03-04","halt","trading",None,"halted","hold_execution"
    yield "RUSL","2022-03-18","2022-03-18","proceeds","liquidation_usd_per_share",None,"2.46712","terminal"


def build(folder, catalog_id):
    meta, rows = catalog._read(folder, catalog_id)
    links = {row["code"]:row for row in rows if row["code"] in IDENTITIES}
    require(links.keys()==IDENTITIES.keys() and
            all(row["identities"]==1 and row["isin"]==IDENTITIES[code]
                for code,row in links.items()), "Recheck directory identity before attaching events")
    manifest = dict(schema=1, catalog=catalog_id, checkpoint=meta["checkpoint"], reviewed="2026-12-22",
                    complete_history=False, research_authorized=False)
    with TemporaryDirectory(dir=folder) as tmp:
        f = Path(tmp)/"history.sqlite"
        f.touch(mode=0o600)
        db = sqlite3.connect(f)
        try:
            with db:
                db.execute("CREATE TABLE metadata(manifest TEXT)")
                db.execute("INSERT INTO metadata VALUES (?)", (json_bytes(manifest).decode(),))
                db.execute("""CREATE TABLE events(
                    code TEXT, directory_isin TEXT, published TEXT, first_session TEXT,
                    source_url TEXT, field TEXT, prior_json TEXT, new_json TEXT, status TEXT,
                    PRIMARY KEY(code,field,first_session,published))""")
                for s,pub,day,source,field,old,new,status in events():
                    db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?)",
                               (s,IDENTITIES[s],pub,day,SOURCES[source],field,
                                json.dumps(old),json.dumps(new),status))
                db.execute("""CREATE TABLE review_sources(code TEXT, reviewed TEXT, url TEXT)""")
                db.execute("INSERT INTO review_sources VALUES ('GCC',?,?)",
                           (manifest["reviewed"],SOURCES["gcc_filing"]))
        finally:
            db.close()
        key = digest(f.read_bytes())
        dest = folder/(key+".mandates.sqlite")
        try:
            os.link(f,dest)
        except FileExistsError:
            require(digest(_read(dest,16<<20))==key,"Corrupt existing event database")
    return key


def _database(folder, key):
    require(type(key) is str and _HASH.fullmatch(key), "Invalid history ID")
    data = _read(_folder(folder)/(key+".mandates.sqlite"),16<<20)
    require(digest(data)==key, "Historical mandate checksum mismatch")
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(data)
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        meta = json.loads(db.execute("SELECT manifest FROM metadata").fetchone()[0])
        require(meta["schema"]==1 and meta["research_authorized"] is False,
                "Unknown history schema")
        return db, meta
    except Exception:
        db.close()
        raise


def exposure(folder, key, root):
    """Retrospective event overlaps. Never feed future changes into the selection process."""
    from quantlab.catalog_priority import priority
    db, meta = _database(folder,key)
    try:
        changes = [dict(row, earlier=0, on_or_after=0) for row in db.execute("""
            SELECT DISTINCT code,field,first_session FROM events ORDER BY code,first_session,field
        """)]
    finally:
        db.close()

    def record(day, symbols):
        held = set(symbols)
        for change in changes:
            if change["code"] in held:
                change["earlier" if day < change["first_session"] else "on_or_after"] += 1

    review = priority(folder,meta["catalog"],root,on_fill=record)
    return dict(history=key, runs=review["runs"], total=review["total"], changes=changes,
                retrospective=True, research_authorized=False)


def history(folder, key, code, session, as_of):
    """Only include documents published before the as-of day, and changes in effect by session."""
    for day in (session, as_of):
        require(date.fromisoformat(day).isoformat()==day,"Expected ISO date")
    require(as_of<=session, "As-of cannot be later than the requested session")
    db, _ = _database(folder, key)
    try:
        rows = db.execute("""SELECT field,first_session,published,source_url,prior_json,new_json,status
            FROM events WHERE code=? AND published < ? AND first_session <= ?
            ORDER BY first_session,published,field""", (code,as_of,session))
        changes = []
        for r in rows:
            item = dict(r)
            for k in ("prior","new"):
                item[k] = json.loads(item.pop(k+"_json"))
            changes.append(item)
    finally:
        db.close()
    return dict(code=code, session=session, as_of=as_of, history=key, changes=changes,
                complete_history=False, research_authorized=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=DEFAULT_ROOT/"instrument-catalogs")
    actions = cli.add_subparsers(dest="action", required=True)
    actions.add_parser("build").add_argument("catalog")
    check = actions.add_parser("exposure")
    check.add_argument("key")
    check.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    lookup = actions.add_parser("history")
    lookup.add_argument("key")
    lookup.add_argument("code")
    lookup.add_argument("session")
    lookup.add_argument("--as-of")
    args = cli.parse_args()
    if args.action == "build":
        print(build(args.folder, args.catalog))
    elif args.action=="exposure":
        print(json.dumps(exposure(args.folder,args.key,args.root),indent=2,sort_keys=True))
    else:
        print(json.dumps(history(args.folder,args.key,args.code,args.session,args.as_of or args.session),
                         indent=2,sort_keys=True))
