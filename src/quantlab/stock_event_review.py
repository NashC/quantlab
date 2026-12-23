"""Offline volume localization and retrospective spin-off marks, never a waiver.

All distributed securities are marked on the vendor collision day for diagnostic
comparison only. Final ratios may be published later. No delivery or sale assumed.
"""
from datetime import date, timedelta
from decimal import Decimal as D, localcontext
import json

from quantlab import pilot_projection, stock_action_resolution, stock_notices
from quantlab.calendar import xnys
from quantlab.historian import require

WINDOWS = {"FICO":"2023-03-20", "JBL":"2023-12-18", "CRH":"2025-12-22"}
ISINS = {"FICO":"US3032501047", "JBL":"US4663131039", "CRH":"IE0001827041",
         "SPY":"US78462F1030", "FG":"US30190A1043", "FNF":"US31620R3030",
         "FWONA":"US5312297717", "BATRK":"US0477263026", "HHH":"US44267T1025",
         "SEG":"US8122152007"}
# Child, child shares per stated number of parent shares, separate ordinary USD cash.
SPINS = {
    ("FNF","2022-12-01"): ("FG",68,1000,"0"),
    ("FNF","2025-12-17"): ("FG",6,100,"0.52"),
    ("FWONA","2023-07-20"): ("BATRK",28960604,10**9,"0"),
    ("HHH","2024-08-01"): ("SEG",1,9,"0"),
}


def localize(rows, sessions, flags):
    """Count all flagged bars, including those strictly after a proposed window."""
    require(sessions and sorted(set(sessions))==sessions,"Bad calendar")
    require(rows and all(v is not None and v>=0 for _,v,_ in rows)
            and [r[0] for r in rows]==sorted({r[0] for r in rows}),"Bad volume history")
    zeros = [day for day,v,_ in rows if v==0]
    require(flags==({"zero_volume":len(zeros)} if zeros else {})
            and all(type(v) is int for v in flags.values()),"Unreconciled flags")
    window = [(day,v) for day,v,_ in rows if sessions[0]<=day<=sessions[-1]]
    require([r[0] for r in window]==sessions,"Window coverage mismatch")
    return dict(total_bars=len(rows),zero_count=len(zeros),first_zero=zeros[0] if zeros else None,
                last_zero=zeros[-1] if zeros else None,
                flat_zeros=sum(1 for _,v,flat in rows if v==0 and flat),
                earlier=sum(day<sessions[0] for day in zeros),
                in_window=sum(v==0 for _,v in window),
                later=sum(day>sessions[-1] for day in zeros),
                min_window_volume=str(min(v for _,v in window)))


def volume(db, code, sessions):
    captures = db.execute("""SELECT source_rows,intake_state,issues FROM receipts
        WHERE code=? AND kind='eod' AND market='US'""",[code]).fetchall()
    require(len(captures)==1,"Ambiguous prices")
    count,state,issues = captures[0]
    flags = json.loads(issues)
    rows = db.execute("""SELECT session::VARCHAR, volume,
           open_price=high AND high=low AND low=close_price
           FROM prices JOIN receipts USING(id) WHERE code=? ORDER BY session""",[code]).fetchall()
    require(len(rows)==count and state==("REVIEW" if flags else "STORED"),"Changed delivery")
    result = localize(rows,sessions,flags)
    for table in ("distributions","splits"):
        result[table] = db.execute(f"""SELECT count(*) FROM {table} JOIN receipts USING(id)
            WHERE code=? AND (ex_date IS NULL OR ex_date BETWEEN ? AND ?)""",
            [code,sessions[0],sessions[-1]]).fetchone()[0]
    return result


def window(db, code, day):
    notice = stock_notices.NOTICES[day]
    require(notice["verified"] is True and code in notice["added"] and notice["announced"]<day,
            "Notice mismatch")
    start = date.fromisoformat(day)
    end = start+timedelta(days=45)
    sessions = [str(s.date()) for s in xnys(start,end).sessions_in_range(start,end)[:22]]
    require(len(sessions)==22 and sessions[0]==day,"Bad effective date")
    return dict(source=notice["source"],decision=day,purchase=sessions[1],sale=sessions[-1],
                sessions=len(sessions),stock=volume(db,code,sessions),
                benchmark=volume(db,"SPY",sessions))


def mark(key, child_close):
    """Gross fractional entitlement per parent share before cash-in-lieu rounding."""
    require(key in SPINS and child_close.is_finite() and child_close>0,"Bad mark")
    child,n,d,cash = SPINS[key]
    with localcontext() as ctx:
        ctx.prec = 48
        value = child_close*n/d
        return dict(parent=key[0],day=key[1],child=child,units=f"{n}/{d}",
                    child_close_usd=str(child_close),ordinary_cash_usd=cash,
                    stock_value_usd=str(value.quantize(D("0.00000001"))),
                    gross_value_usd=str((value+D(cash)).quantize(D("0.00000001"))),
                    bookable=False)


def spin(db, key):
    parent,day = key
    child = SPINS[key][0]
    rows = db.execute("""SELECT close_price,volume>0 AND low>0 AND
        close_price BETWEEN low AND high AND open_price BETWEEN low AND high
        FROM prices JOIN receipts USING(id) WHERE code=? AND session=?""",[child,day]).fetchall()
    require(len(rows)==1 and rows[0][1], "Missing, duplicate or invalid child price")
    row = mark(key,rows[0][0])
    event = db.execute("""SELECT terms,original_amount,currency FROM
           (SELECT code,ex_date,terms FROM splits JOIN receipts USING(id))
           JOIN (SELECT code,ex_date,original_amount,currency FROM distributions JOIN receipts USING(id))
           USING(code,ex_date) WHERE code=? AND ex_date=?""",[parent,day]).fetchall()
    require(len(event)==1 and event[0][2]=="USD","Missing matched event")
    kind,_,source = stock_action_resolution.SPECIAL[key]
    require(kind=="spin","Changed classification")
    sources = [source]
    if parent=="FWONA":
        sources.append("https://www.libertymedia.com/investors/stock-cost-basis")
    if key==("FNF","2025-12-17"):
        sources.append("https://www.investor.fnf.com/news-releases/news-release-details/"
                       "fidelity-national-financial-announces-4-increase-quarterly-0/")
    return dict(row,sources=sources,vendor_terms=event[0][0],vendor_cash=str(event[0][1]))


def aliases(db,code,isin):
    rows = db.execute("""SELECT code,isin,venue,currency FROM listings WHERE market='US' AND
            (upper(trim(code))=? OR upper(trim(isin))=?) ORDER BY code""",[code,isin]).fetchall()
    require([r[:2] for r in rows if r[0].strip().upper()==code]==[(code,isin)]
            and all(r[3]=="USD" for r in rows),"Unexpected lookup")
    return [dict(code=c,venue=v) for c,_,v,_ in rows if c!=code]


def review():
    with pilot_projection.open_panel(sorted(ISINS)) as db:
        require(not db.execute("SELECT 1 FROM rejects LIMIT 1").fetchone(),"Unassigned rows")
        conflicts = {c:other for c,i in ISINS.items() if (other:=aliases(db,c,i))}
        require(not (set(conflicts)-WINDOWS.keys()),"Ambiguous mark")
        return dict(schema=1,receipt_lineage=pilot_projection.LINEAGE,identity_blocks=conflicts,
                    receipts=dict(db.execute("SELECT job,sha256 FROM receipts ORDER BY job").fetchall()),
                    windows={code:window(db,code,day) for code,day in WINDOWS.items()},
                    retrospective_marks=[spin(db,k) for k in sorted(SPINS)],
                    research_authorized=False,eligible_for_backtest=False)


if __name__=="__main__":
    print(json.dumps(review(),sort_keys=True))
