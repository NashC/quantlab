"""Issuer terms and raw overlap diagnostics. No portfolio adjustments or eligibility changes.

Each key uses the vendor ex-date, not necessarily the date a distribution was received.
Amounts for ordinary splits are per original share. Mixed payouts require holder
elections or actual allocation, and spin-offs require separate security valuations.
"""
from collections import Counter
from datetime import date
from quantlab.calendar import xnys
from decimal import Decimal as D, localcontext
import json

from quantlab import pilot_projection as pilot, stock_exit_evidence as exits
from quantlab.codec import digest
from quantlab.explore_inputs import _read
from quantlab.historian import require

SEC = exits.SEC
CBSH = ("https://investor.commercebank.com/news-info/financial-news-releases/press-release/"
        "{}/Commerce-Bancshares-Inc{}-Declares-Stock-Dividend-and-Quarterly-Cash-Dividend-on-"
        "Common-Stock/default.aspx")
# kind, treatment, evidence. Never infer a new share count from a price adjustment.
SPECIAL = {
    ("CNQ","2022-08-22"): ("fx","CAD 1.50 special dividend. Verify USD conversion and split flag.",
        "https://www.cnrl.com/upload/media_element/1397/371b3b3c9828/0804-q222-front-end.pdf#page=4"),
    ("FNF","2022-12-01"): ("spin","68 F&G shares per 1000 FNF.",
        "https://www.investor.fnf.com/static-files/c59234e4-c74a-4188-820e-73ee6289dd8c#page=2"),
    ("FNF","2025-12-17"): ("spin","6 F&G shares per 100 FNF. Separate USD 0.52 cash dividend.",
        SEC+"1331875/000133187525000169/fnf-20251218.htm"),
    ("FWONA","2023-07-20"): ("spin","Atlanta Braves Holdings Series C distribution.",
        SEC+"1560385/000110465924052085/tm242810d2_def14a.htm"),
    ("HHH","2024-08-01"): ("spin","One Seaport Entertainment Group share per nine HHH.",
        "https://investor.howardhughes.com/news-releases/news-release-details/"
        "howard-hughes-holdings-announces-completion-spinoff-seaport"),
    ("GECC","2020-11-27"): ("mixed","USD 0.083 with cash election cap.",
        SEC+"1675033/000156459020045843/gecc-8k_20200930.htm"),
    ("GLPI","2020-08-14"): ("mixed","USD 0.60 total payable in cash and shares.",
        SEC+"1575965/000119312520219162/d21139dex991.htm"),
    ("GLPI","2020-11-13"): ("mixed","USD 0.60 total payable in cash and shares.",
        SEC+"1575965/000157596521000011/glpi-20201231ex991.htm"),
    ("IVR","2020-05-20"): ("mixed","USD 0.50 total subject to cash cap.",
        SEC+"1437071/000143707120000014/ivrpressrelease05092020.htm"),
    ("ICMB","2020-06-18"): ("component_review","USD 0.15 plus 0.03. Verify stock component.",
        SEC+"1578348/000095017023049175/icmb-20230630.htm"),
}
# Contractual gross units, cash USD per old share. Not proof of actual settlement.
TERMS = {
    ("CBSH",day): ("1.05",cash,CBSH.format(day[:4],"-" if day.startswith("2025") else "."))
    for day,cash in [("2020-12-01","0.27"),("2021-12-01","0.2625"),
                     ("2024-12-03","0.27"),("2025-12-02","0.275")]
}
TERMS.update({
    ("FSK","2020-06-16"): ("0.25","0.15",SEC+"1422183/000138713120005678/ex99-1.htm"),
    ("TRI","2023-06-23"): ("0.963957","4.67","https://www.thomsonreuters.com/en/press-releases/"
        "2023/june/thomson-reuters-announces-share-consolidation-ratio-for-return-of-capital-transaction"),
})


def diagnose(code, day, terms, cash, currency, before, after):
    """Ex-day gross entitlement sensitivity in bp of prior close, excluding fractions."""
    with localcontext() as ctx:
        ctx.prec = 50
        n,d = map(D,terms.split("/"))
        require(currency=="USD" and min(before,after,n,d,cash)>0,"Unexpected distribution")
        units = n/d
        key = code,day
        row = dict(code=code,day=day,scope="warmup" if day<"2021" else "study",
                   vendor_units=str(units),vendor_cash=str(cash),bookable=False)
        if key in SPECIAL:
            kind,details,source = SPECIAL[key]
            if key==("FNF","2025-12-17"):
                row["cash_source"]=("https://www.investor.fnf.com/news-releases/news-release-details/"
                                    "fidelity-national-financial-announces-4-increase-quarterly-0/")
            return dict(row,kind=kind,details=details,source=source)
        require(key in TERMS,"Unreviewed collision")
        ratio,amount,source = TERMS[key]
        if code=="TRI":
            row["assumption"]="Participating shares only. Verify opt-out and fractional treatment."
        # Quantify the error from booking both fields literally, not a return forecast.
        difference = (units-D(ratio))*after + cash-D(amount)
        return dict(row,kind="gross_terms",units=ratio,usd_per_old=amount,source=source,
                    literal_overstatement_bp=str((10000*difference/before).quantize(D("0.000001"))))


def collisions(db, expected):
    rows = db.execute("""
        WITH bars AS (
            SELECT code,session,close_price,
                   lag(close_price) over(partition by code order by session) prior_close,
                   lag(session) over(partition by code order by session) prior_session,
                   count(*) over(partition by code,session) copies
            FROM prices JOIN receipts USING(id) WHERE close_price>0
        ), dividends AS (
            SELECT code,ex_date,original_amount,currency FROM distributions JOIN receipts USING(id)
        ), changes AS (
            SELECT code,ex_date,terms FROM splits JOIN receipts USING(id)
        )
        SELECT code,cast(ex_date as varchar),terms,original_amount,currency,prior_close,close_price,prior_session,copies
        FROM changes JOIN dividends USING(code,ex_date)
        JOIN bars USING(code) WHERE session=ex_date AND ex_date BETWEEN '2020-01-01' AND '2025-12-31'
        ORDER BY code,ex_date
    """).fetchall()
    require(Counter(r[:2] for r in rows)==Counter(expected),"Collision dates changed")
    cal = xnys(date(2020,1,1),date(2025,12,31))
    for row in rows:
        require(row[-1] == 1 and cal.is_session(row[1]) and
                cal.previous_session(row[1]).date() == row[-2], "Missing prior session for collision")
        require(db.execute("""SELECT count(*) FROM prices JOIN receipts USING(id)
                               WHERE code=? AND session=?""",[row[0],row[-2]]).fetchone()==(1,),
                "Ambiguous prior close")
    return [diagnose(*r[:-2]) for r in rows]


def overlap(db, old, new, start, end):
    counts = db.execute("""
        WITH b AS (SELECT code,session,close_price,volume FROM prices JOIN receipts USING(id)
                   WHERE session BETWEEN ? AND ? AND close_price>0)
        SELECT count(*),count(*) filter(where a.close_price=b.close_price),
               count(*) filter(where a.volume=b.volume),count(distinct a.session)
        FROM b a JOIN b USING(session) WHERE a.code=? AND b.code=?
    """,[start,end,old,new]).fetchone()
    require(counts[0]>0 and counts[0]==counts[3],"Missing or duplicated overlap")
    return dict(addresses=[old,new],start=start,end=end,common_sessions=counts[0],
                equal_closes=counts[1],equal_volumes=counts[2])


def identities(db, reviews):
    for code,isin in {"BXS":"US05971J1025","ORIO":"CA68627G1046"}.items():
        require(db.execute("SELECT isin FROM listings WHERE code=?",[code]).fetchall()==[(isin,)],
                "Unexpected alias")
    last = db.execute("""SELECT max(session) FROM prices JOIN receipts USING(id)
                         WHERE code='MGIC' AND close_price>0""").fetchone()[0]
    require(str(last)==reviews["MGIC"]["last_positive"],"Last observation changed")
    halt = reviews["MGIC"]["exchange_last_trade"]
    import exchange_calendars as calendars
    sessions = calendars.get_calendar("XNYS").sessions_in_range(str(last),halt)
    return {
        "CADE":dict(source=reviews["CADE"]["event"]["predecessor"]["source"],
            details="BXS survived and took the CADE ticker. Do not apply the 0.70 exchange to BXS.",
            before=overlap(db,"BXS","CADE","2021-01-01","2021-10-28"),
            after=overlap(db,"BXS","CADE","2021-10-29","2021-11-05")),
        "MOGO":dict(source=reviews["MOGO"]["event"]["sources"][0],new_isin="CA68627G1046",
            details="ORIO ticker effective January 2. Do not count both addresses.",
            before=overlap(db,"MOGO","ORIO","2025-12-29","2025-12-31"),
            after=overlap(db,"MOGO","ORIO","2026-01-02","2026-01-05")),
        "MGIC":dict(source=SEC+"876779/000087677926000003/ea0278176-6k_magic.htm",
            exchange_source=reviews["MGIC"]["event"]["sources"][0],
            last_positive=str(last),halt_after_session=halt,
            missing_us_sessions=[str(s.date()) for s in sessions if s.date()>last],
            details="US exchange calendar gap through confirmed halt. Trades not imputed."),
    }


def review(path=exits.REPORT):
    reviews = {r["code"]:r for r in exits.review(path)["rows"]}
    raw = _read(path,32<<20)
    require(digest(raw)==exits.SHA,"Unexpected stock screen")
    expected = [(c,e["date"]) for c,r in json.loads(raw)["rows"].items()
                for e in r["actions"]["unresolved_events"]]
    require(Counter(expected)==Counter(list(TERMS)+list(SPECIAL)),"Unexpected action cohort")
    codes = sorted({c for c,_ in expected}|{"CADE","BXS","MOGO","ORIO","MGIC"})
    with pilot.open_panel(codes) as db:
        events = collisions(db,expected)
        links = identities(db,reviews)
    return dict(schema=1,stock_sha256=exits.SHA,receipt_lineage=pilot.LINEAGE,
                events=events,identities=links,counts=Counter(e["kind"] for e in events),
                research_authorized=False,eligible_for_backtest=False)


if __name__=="__main__":
    print(json.dumps(review(),sort_keys=True))
