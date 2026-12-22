"""Read-only diagnostics comparing the US archive to other stored delivery sources."""
from datetime import date
from decimal import Decimal
from pathlib import Path

from quantlab import archive_catalog, world_trade_dates as dates
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.explore_eligibility import _split
from quantlab.historian import require
from quantlab.history_coverage import STARTS
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import _replay, _check_independence
from quantlab.history_sources import _read, member_hashes
from quantlab.history_workbooks import gld_prices

INVENTORIES = (
    "ab3646bb9b9b39ce28c9cc54a01736012e386739867baf628080d51ad961c6e1",
    "9ac75e7552c9a4de40d3e9d377435a5ae9efcbe1c75f0db7e6cdba5ab301c9a2",
)
ISSUER = "1771db9e93735a661491ce4f2d775f981dc0ca91f9c4c1265aca78239c066e52"


def price(days,primary,secondary):
    """Exact quotes and half-cent disagreements are reported separately."""
    conflicts,missing_primary,missing_reference = [],[],[]
    checked = exact = 0
    for d in days:
        a,b = primary.get(d),secondary.get(d)
        if a is None or a<=0:
            missing_primary.append(d)
        if b is None or b<=0:
            missing_reference.append(d)
        if a is None or b is None or min(a,b)<=0:
            continue
        checked += 1
        exact += int(a==b)
        if abs(a-b)>Decimal("0.005"):
            conflicts.append(dict(date=d,archive=str(a),reference=str(b)))
    return dict(expected=len(days),checked=checked,exact=exact,matched=checked-len(conflicts),
                missing_archive=missing_primary,missing_reference=missing_reference,
                conflicts=conflicts,complete=bool(days) and checked==len(days) and not conflicts)


def actions(days,primary,ledger):
    """Compare the union of events within the attested window. No implicit zero elsewhere."""
    covered = {d for d in days if ledger and ledger.first<=d<=ledger.through}
    reference = ledger.rows if ledger else {}
    conflicts = []
    events = sorted((primary.keys() | reference.keys()) & covered)
    for d in events:
        a,b = primary.get(d),reference.get(d)
        if a is None or b is None or a!=Decimal(b):
            conflicts.append(dict(date=d,archive=None if a is None else str(a),reference=b))
    calendar = set(days)
    # Never infer that non-session reference events are evidence of no actions.
    off_calendar = sorted(d for d in primary.keys() | reference.keys()
                          if days and days[0]<=d<=days[-1] and d not in calendar)
    outside = sorted(primary.keys()-covered)
    provisional = bool(ledger and ledger.provisional(days[0],days[-1]))
    return dict(expected=len(days),covered_sessions=len(covered),checked=len(events),
                matched=len(events)-len(conflicts),conflicts=conflicts,unverified_events=outside,off_calendar=off_calendar,
                provisional=provisional,complete=bool(days) and len(covered)==len(days)
                and not (provisional or conflicts or outside or off_calendar))


def references(home):
    _,key,ledgers = _read_evidence(home/"history/p411a-20261213/issuers",{"provider":"EODHD"})
    require(key==ISSUER,"Different issuer record")
    refs = {}
    for pin in INVENTORIES:
        files,manifest,_,prices = _replay(home,pin,None)
        _check_independence(ledgers,set(manifest["files"].values()) | member_hashes(files.items()))
        for symbol,fund in manifest["funds"].items():
            if not fund["raw"]:
                continue
            invalid = set(fund["raw"]["invalid_bars"])
            valid = {d:Decimal(r["close"]) for (s,d),r in prices["raw"].items()
                     if s==symbol and d not in invalid}
            if symbol in refs:
                require(valid==refs[symbol][1],"Inconsistent repeated series")
                refs[symbol][0].append(pin)
            else:
                refs[symbol] = ([pin],valid)
    workbook = _read(home/"history/prices-20261212-8696b74/GLD.xlsx")
    require(digest(workbook)==GLD and "GLD" not in refs,"Different GLD reference")
    refs["GLD"] = ([GLD],{r["date"]:Decimal(r["close"]) for r in gld_prices(workbook)
                           if Decimal(r["volume"])>0 and Decimal(r["close"])>0})
    return ledgers,refs


GLD = "769cd8594e8de0a942f9cd285eaa2a63f79994ff661fd5b6826efc8c1e5b60f1"


def pull(db,days):
    funds = {s:dict(price={},dividends={},splits={},receipts={}) for s in STARTS}
    for s,kind,sha,n in db.execute("""
        SELECT code,kind,sha256,source_rows FROM receipts WHERE market='US'
        AND code IN (SELECT unnest(?)) AND kind IN ('eod','div','splits')
    """,[sorted(funds)]).fetchall():
        require(kind not in funds[s]["receipts"],"Ambiguous archive source")
        funds[s]["receipts"][kind] = dict(sha256=sha,rows=n)
    for kind,table,cols,field in [
        ("eod","prices","session,close_price,volume","price"),
        ("div","distributions","ex_date,original_amount,currency","dividends"),
        ("splits","splits","ex_date,terms,NULL","splits")]:
        for s,d,value,unit in db.execute(f"""
            SELECT code,{cols} FROM receipts JOIN {table} USING(id)
            WHERE market='US' AND kind=? AND code IN (SELECT unnest(?))
            AND {cols.split(',')[0]} BETWEEN ? AND ?
        """,[kind,sorted(funds),days[0],days[-1]]).fetchall():
            book = funds[s][field]
            day = d.isoformat()
            if day in book or (kind=="eod" and not (unit and unit>0)) or (kind=="div" and unit!="USD"):
                value = None
            elif kind=="splits":
                value = _split(value)
            book[day] = value
    return funds


def audit(home):
    ledgers,refs = references(home)
    first,last = date(2011,1,3),date(2025,12,31)
    days = [d.date().isoformat() for d in xnys(first,last).sessions_in_range(first,last)]
    with archive_catalog.verified_snapshot(dates.DEFAULT_DATABASE,dates.DEFAULT_QUALITY) as (db,(cp,directory)):
        books = pull(db,days)
    funds = {}
    for s,book in books.items():
        ids,prices = refs.get(s,([],{}))
        fund = dict(price=price(days,book["price"],prices),price_sources=ids,receipts=book["receipts"])
        for field in ("dividends","splits"):
            fund[field] = actions(days,book[field],ledgers[s].get(field))
        for field,kind in (("price","eod"),("dividends","div"),("splits","splits")):
            if kind not in book["receipts"]:
                fund[field]["complete"] = False
        funds[s] = fund
    summary = dict(core_funds=len(funds),directory=len(directory),sessions=len(days),
                   price_funds=len(refs),complete_funds=0)
    for field in ("price","dividends","splits"):
        items = [fund[field] for fund in funds.values()]
        summary[field] = dict(checked=sum(x["checked"] for x in items),
                              matched=sum(x["matched"] for x in items),
                              conflicts=sum(len(x["conflicts"]) for x in items),
                              complete=sum(x["complete"] for x in items))
    summary["complete_funds"] = sum(all(f[k]["complete"] for k in ("price","dividends","splits"))
                                     for f in funds.values())
    report = dict(schema=1,checkpoint=cp,first=days[0],through=days[-1],summary=summary,funds=funds,
                  issuer_sha256=ISSUER,marilux=INVENTORIES,gld=GLD,close_tolerance_usd="0.005",
                  research_authorized=False,certified=False,upstream_independence_verified=False)
    report["report_sha256"] = digest(json_bytes(report))
    return report


if __name__=="__main__":
    print(json_bytes(audit(Path.home()/".quantlab")).decode(),end="")
