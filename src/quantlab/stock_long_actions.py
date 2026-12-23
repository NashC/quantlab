"""Reviewed 2024–25 US actions for the fixed seven additions and SPY.

Retrospective audit only. Feed events to the opening ledger on their session.
The full list and subsequent issuer disclosures must never enter allocation.
Use unadjusted shares. Adjusted prices only check for missing basis changes.
"""
from datetime import date
from decimal import Decimal as D, localcontext
import json
import re

from quantlab import independent_june
from quantlab.calendar import xnys
from quantlab.historian import require

FIRST, LAST = "2023-12-29", "2025-12-31"
ISINS = dict(ABNB="US0090661010", BLDR="US12008R1077", BX="US09260D1072",
             FICO="US3032501047", JBL="US4663131039", PANW="US6974351057",
             SPY="US78462F1030", UBER="US90353T1007")
SOURCES = {
    "BX":"https://ir.blackstone.com/tax-info-dividends/default.aspx",
    "JBL":"https://investors.jabil.com/stock-information/dividend-history/default.aspx",
    "PANW":"https://investors.paloaltonetworks.com/investor-resources/investor-faqs",
    "SPY":independent_june.URL,
}
# Retrospective cash-policy context only. Not proof of a complete split history.
SEC = "https://www.sec.gov/Archives/edgar/data/"
POLICY = {
    "FICO":SEC+"814547/000081454726000042/fico-20260930.htm",
    "PANW":SEC+"1327567/000132756726000033/panw-20261031.htm",
    "UBER":SEC+"1543151/000154315126000015/uber-20251231.htm",
    "BLDR":SEC+"1316835/000119312526054643/bldr-20251231.htm",
    "ABNB":SEC+"1559720/000155972026000004/abnb-20251231.htm",
}
# Ex-day, record, payable, gross USD, public date if separately verified.
# SPY transcribed from worksheet 1 of independent_june.WORKBOOK, not January schedules.
CASH = {
    "BX": [
        ("2024-02-02","2024-02-05","2024-02-12","0.94","2024-01-25"),
        ("2024-04-26","2024-04-29","2024-05-06","0.83","2024-04-18"),
        ("2024-07-29","2024-07-29","2024-08-05","0.82","2024-07-18"),
        ("2024-10-28","2024-10-28","2024-11-04","0.86","2024-10-17"),
        ("2025-02-10","2025-02-10","2025-02-18","1.44","2025-01-30"),
        ("2025-04-28","2025-04-28","2025-05-05","0.93","2025-04-17"),
        ("2025-08-04","2025-08-04","2025-08-11","1.03","2025-07-24"),
        ("2025-11-03","2025-11-03","2025-11-10","1.29","2025-10-23"),
    ],
    "JBL": [(ex,record,pay,"0.08",None) for ex,record,pay in [
        ("2024-02-14","2024-02-15","2024-03-04"),
        ("2024-05-14","2024-05-15","2024-06-04"),
        ("2024-08-15","2024-08-15","2024-09-04"),
        ("2024-11-15","2024-11-15","2024-12-03"),
        ("2025-02-18","2025-02-18","2025-03-04"),
        ("2025-05-15","2025-05-15","2025-06-03"),
        ("2025-08-15","2025-08-15","2025-09-03"),
        ("2025-11-17","2025-11-17","2025-12-02"),
    ]],
    "SPY": [
        ("2024-03-15","2024-03-18","2024-04-30","1.594937",None),
        ("2024-06-21","2024-06-21","2024-07-31","1.759024",None),
        ("2024-09-20","2024-09-20","2024-10-31","1.745531",None),
        ("2024-12-20","2024-12-20","2025-01-31","1.965548",None),
        ("2025-03-21","2025-03-21","2025-04-30","1.695528",None),
        ("2025-06-20","2025-06-20","2025-07-31","1.761117",None),
        ("2025-09-19","2025-09-19","2025-10-31","1.831114",None),
        ("2025-12-19","2025-12-19","2026-01-30","1.993368",None),
    ],
}
BX_EARLY = {"2025-02-10":"2025-01-28", "2025-04-28":"2025-04-15"}
DIFFERENCES = dict(
    BX="Use issuer January 30 and April 17, 2025, not January 28 or April 15 from intake.",
    SPY="Eight vendor amounts rounded to five places. Use six issuer places on ex-day only. "
        "January schedule metadata is not evidence of an announced amount.",
    JBL="Use the ex-day, not an unverified earlier announcement, for availability.",
    workbook_sha256=independent_june.WORKBOOK,
)


def _cash(code, rows, sha):
    expected = {ex:(record,pay,amount,public) for ex,record,pay,amount,public in CASH.get(code,[])}
    require(len(rows)==len(expected) and {r[0] for r in rows}==expected.keys(),
            f"Missing or ambiguous cash history for {code}")
    events = []
    for ex,record,pay,currency,value,declared,period in rows:
        rec,due,amount,public = expected[ex]
        archived = D(amount).quantize(D("0.00001")) if code=="SPY" else D(amount)
        require((record,pay,currency,value,period)==(rec,due,"USD",archived,"Quarterly"),
                f"Unexplained distribution mismatch for {code}")
        require(declared and date.fromisoformat(declared).isoformat()==declared<=ex and
                (code!="BX" or declared==BX_EARLY.get(ex,public)), "Unexpected declaration")
        evidence = sha+" "+SOURCES[code]
        if code=="SPY":
            evidence += " "+independent_june.WORKBOOK
        events.append(dict(security_id=code, session=ex, kind="dividend", known_on=public or ex,
                           settlement=pay, cash_per_share=amount, evidence=evidence))
    return events


def _receipt(db, code, kind, table):
    captures = db.execute("""SELECT id,job,sha256,source_rows,intake_state,issues
        FROM receipts WHERE market='US' AND code=? AND kind=?""",[code,kind]).fetchall()
    require(len(captures)==1,"Missing action delivery")
    rid,job,sha,n,state,issues = captures[0]
    require(job==f"{kind} US {code}" and sha and re.fullmatch("[a-f0-9]{64}",sha)
            and ((state=="STORED" and n>0 and json.loads(issues)=={})
                 or (state=="REVIEW" and n==0 and json.loads(issues)=={"empty":1})),
            "Invalid action receipt")
    require(db.execute(f"""SELECT count(*),count(distinct ordinal),count(ex_date),
        min(ordinal),max(ordinal)
        FROM {table} WHERE id=?""",[rid]).fetchone()==(n,n,n,0 if n else None,n-1 if n else None),
        "Incomplete action rows")
    return rid,sha


def _check_basis(rows, days, events):
    require([r[0] for r in rows]==days and all(c and c>0 and a and a>0 for _,c,a in rows),
            "Missing or invalid prices")
    by_date = {e["session"]:e for e in events}
    require(len(by_date)==len(events) and by_date.keys()<=set(days[1:]),"Ambiguous basis")
    with localcontext() as ctx:
        ctx.prec=50
        for (_,prior,adjusted),(day,close,current) in zip(rows,rows[1:]):
            event = by_date.get(day,{})
            # Vendor backward adjustment is a diagnostic, not cash reinvestment.
            base = prior-D(event.get("cash_per_share","0"))
            require(base>0 and abs(current/adjusted-close*D(event.get("ratio","1"))/base)
                    <=D("0.0001"),f"Unexplained price basis on {day}")


def sessions():
    start,end = date.fromisoformat(FIRST),date.fromisoformat(LAST)
    return [str(d.date()) for d in xnys(start,end).sessions_in_range(start,end)]


def extract(db,codes,days):
    """Replay only the fixed calendar from a checked pilot_projection panel."""
    codes,days = list(codes),list(days)
    require(days==sessions() and codes and set(codes)<=ISINS.keys()
            and len(codes)==len(set(codes)),"Unexpected long action scope")
    require(not db.execute("SELECT 1 FROM rejects LIMIT 1").fetchone(),"Rejected rows")
    result = []
    for code in codes:
        require(db.execute("""SELECT code,isin,currency FROM listings WHERE market='US'
            AND (upper(trim(code))=? OR upper(trim(isin))=?)""",
            [code,ISINS[code]]).fetchall()==[(code,ISINS[code],"USD")],"Ambiguous security")
        rid,sha = _receipt(db,code,"div","distributions")
        rows = db.execute("""SELECT ex_date::VARCHAR,recorded,payable,currency,original_amount,
            declared,period FROM distributions WHERE id=? AND ex_date BETWEEN ? AND ?""",
            [rid,FIRST,LAST]).fetchall()
        events = _cash(code,rows,sha)
        rid,sha = _receipt(db,code,"splits","splits")
        splits = db.execute("""SELECT ex_date::VARCHAR,terms FROM splits WHERE id=?
            AND ex_date BETWEEN ? AND ?""",[rid,FIRST,LAST]).fetchall()
        require(splits==([("2024-12-16","2.000000/1.000000")] if code=="PANW" else []),
                f"Unverified split for {code}")
        if splits:
            events.append(dict(security_id=code,session="2024-12-16",known_on="2024-11-20",
                               kind="split",ratio="2",evidence=sha+" "+SOURCES[code]))
        bars = db.execute("""SELECT session::VARCHAR,close_price,adjusted_close FROM prices
            JOIN receipts USING(id) WHERE market='US' AND code=? AND session BETWEEN ? AND ?
            ORDER BY session""",[code,FIRST,LAST]).fetchall()
        _check_basis(bars,days,events)
        result.extend(events)
    return sorted(result,key=lambda e:(e["session"],e["security_id"]))
