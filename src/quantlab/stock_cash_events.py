"""USD dividends for reviewed addition windows on unadjusted opening shares.

The full archive slice is for audit. Never pass it to portfolio selection.
Apply one session before that close's orders. Unpaid claims survive a sale.
A payment date models availability, not proof of broker credit.
"""
from datetime import date
from decimal import Decimal
import json
import re

from quantlab import stock_actions
from quantlab.historian import require

# Symbol, vendor ex-day. Reviewed declaration, public by, record, payable, USD and issuer.
# No inference that a private board approval was already public.
TERMS = {
    ("ERIE", "2024-10-07"): (
        "2024-07-23", "2024-07-25", "2024-10-07", "2024-10-22", "1.275",
        "https://www.sec.gov/Archives/edgar/data/922621/000092262124000018/erie-20240723.htm"),
    ("DELL", "2024-10-22"): (
        "2024-09-18", "2024-09-18", "2024-10-22", "2024-11-01", "0.445",
        "https://investors.delltechnologies.com/news-events/press-releases/detail/145/"
        "dell-technologies-declares-quarterly-cash-dividend"),
    ("WSM", "2025-04-17"): (
        "2025-03-19", "2025-03-19", "2025-04-17", "2025-05-24", "0.66",
        "https://ir.williams-sonomainc.com/investor-information/news-releases/news-release-details/"
        "2025/Williams-Sonoma-Inc--announces-a-16-quarterly-dividend-increase/default.aspx"),
    ("EME", "2025-10-15"): (
        "2025-10-03", "2025-10-03", "2025-10-15", "2025-10-30", "0.25",
        "https://emcorgroup.com/investor-relations/press-releases/2025-news/"
        "emcor-group-inc-declares-regular-quarterly-dividend-4"),
}


def _event(symbol, ex_date, source):
    require((symbol, ex_date) in TERMS, "Unreviewed dividend")
    require(isinstance(source,str) and re.fullmatch("[a-f0-9]{64}",source), "Invalid receipt")
    declared, known, _, pay, amount, issuer = TERMS[symbol, ex_date]
    require(declared <= known < ex_date <= pay, "Dividend timing not verified")
    return dict(symbol=symbol, ex_date=ex_date, pay_date=pay, amount=amount,
                source=source, declared=declared, known_on=known, issuer=issuer)


def extract(db, codes, days):
    """Read complete matched div and split receipts from pilot_projection.open_panel."""
    codes, days = list(codes), list(days)
    require(codes and len(set(codes))==len(codes) and days and
            all(type(d) is str and date.fromisoformat(d).isoformat()==d for d in days)
            and sorted(set(days))==days, "Invalid action scope")
    expected = {(s,d) for s,d in TERMS if s in codes and days[0]<=d<=days[-1]}
    found = {}
    for symbol in codes:
        for kind, table in (("div","distributions"),("splits","splits")):
            captures = db.execute("""SELECT id,job,sha256,source_rows,intake_state,issues
                FROM receipts WHERE market='US' AND code=? AND kind=?""",[symbol,kind]).fetchall()
            require(len(captures)==1, "Missing or duplicate action receipt")
            rid,job,source,count,state,issues = captures[0]
            require(job==f"{kind} US {symbol}" and source and re.fullmatch("[a-f0-9]{64}",source)
                    and ((count>0 and state=="STORED" and json.loads(issues)=={})
                         or (count==0 and state=="REVIEW" and json.loads(issues)=={"empty":1})),
                    "Unreviewed action delivery")
            totals = db.execute(f"""SELECT count(*), count(distinct ordinal), count(ex_date), min(ordinal), max(ordinal)
                FROM {table} WHERE id=?""",[rid]).fetchone()
            require(totals==(count,count,count,0 if count else None,count-1 if count else None) and not db.execute(
                "SELECT 1 FROM rejects WHERE id=? LIMIT 1",[rid]).fetchone(), "Incomplete action history")
            if kind=="splits":
                require(not db.execute("""SELECT 1 FROM splits WHERE id=?
                    AND ex_date BETWEEN ? AND ? LIMIT 1""",[rid,days[0],days[-1]]).fetchone(),
                    "Split requires separate review")
                continue
            rows = db.execute("""SELECT ex_date::VARCHAR,declared,recorded,payable,currency,
                original_amount,period FROM distributions WHERE id=? AND ex_date BETWEEN ? AND ?""",
                [rid,days[0],days[-1]]).fetchall()
            for day,declared,recorded,pay,currency,amount,period in rows:
                key = symbol,day
                require(day in days and key not in found, "Duplicate or non-session action")
                event = _event(symbol,day,source)
                require((declared,recorded,pay,currency,amount,period)==(
                    event["declared"],TERMS[key][2],event["pay_date"],"USD",
                    Decimal(event["amount"]),"Quarterly"), "Issuer and receipt terms differ")
                found[key] = event
    require(found.keys()==expected, "Missing issuer dividend")
    return sorted(found.values(),key=lambda e:(e["ex_date"],e["symbol"]))


def _action(event):
    return dict(kind="dividend", security_id=event["symbol"], session=event["ex_date"],
                known_on=event["known_on"], settlement=event["pay_date"],
                cash_per_share=event["amount"], evidence=event["source"])


def apply(positions, cash, events, session, *, receivables=()):
    """Accrue only on the ex-day. Release existing claims on or after their pay date."""
    today = []
    for event in events:
        if event["ex_date"] != session:
            continue
        require(event==_event(event["symbol"],session,event["source"]), "Changed entitlement")
        today.append(_action(event))
    for claim in receivables:
        origin = claim.get("event", {})
        expected = _event(origin.get("security_id"),origin.get("session"),origin.get("evidence"))
        require(origin==_action(expected), "Changed deferred entitlement")
    return stock_actions.apply_actions(positions,cash,today,session,receivables=receivables)
