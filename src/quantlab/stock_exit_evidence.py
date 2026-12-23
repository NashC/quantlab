"""Retrospective review of the 13 inactive addresses in the 2021–25 US stock screen.

Terms are gross per eligible common share, before fractions, taxes and exceptions.
The directory is a lookup key only. It cannot establish continuity or settlement.
Dates describe the event specified, never the first known date or broker credit.
"""
import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path

from quantlab.codec import digest
from quantlab.explore_inputs import _read
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.historian import require

REPORT = DEFAULT_ROOT/"archive-followup-11653a0/stock-evidence-v3.json"
SHA = "cd16254cfd39ca32a751c5321d40477dd25b8c88c72148fc64eef99075ac21b0"
SEC = "https://www.sec.gov/Archives/edgar/data/"
NASDAQ = "https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-"
# ISIN, venue, issuer event / listing change, gross USD, share ratio, successor, source.
EVENTS = {
    "AES": ("US00130H1059","NYSE","2026-12-02","15.00",None,None,
            SEC+"876661/000087666126000979/ruleprovisionnotice.htm"),
    "AZN_old": ("US0463531089","NASDAQ","2026-02-02",None,"0.5","AstraZeneca NYSE ordinary",
                SEC+"901832/000110465926019130/azn-20251231x20f.htm"),
    "CADE": ("US12740C1036","NYSE","2026-02-01",None,"2.475","Huntington Bancshares",
             SEC+"49196/000114036126003083/ef20064500_8k.htm"),
    "CIVI": ("US17888H1032","NYSE","2026-01-30",None,"1.45","SM Energy",
             SEC+"1509589/000110465926008521/tm264358d6_8k.htm"),
    "CMA": ("US2003401070","NYSE","2026-02-01",None,"1.8663","Fifth Third Bancorp",
            SEC+"28412/000119312526032627/d91282d8k.htm"),
    "FFWM": ("US32026V1044","NYSE","2026-04-01",None,"0.16083","FirstSun Capital Bancorp",
             SEC+"1413837/000110465926038418/tm2610118d2_8k.htm"),
    "GES": ("US4016171054","NYSE","2026-01-23","16.75",None,None,
            SEC+"912463/000087666126000060/ruleprovisionnotice.htm"),
    "GIFI": ("US4023071024","NASDAQ","2026-01-16","12.00",None,None,NASDAQ+"21"),
    "MGIC": ("US5591661039","NASDAQ","2026-02-24",None,"0.58782","Matrix IT",
             NASDAQ+"102"),
    "MOGO": ("CA60800C1095","NASDAQ","2026-01-02",None,None,"ORIO",
             SEC+"1602842/000147793226000172/mogo_ex991.htm"),
    "SEM": ("US81619Q1058","NYSE","2026-07-01","16.50",None,None,
            SEC+"1320414/000110465926079643/tm2619266d7_8k.htm"),
    "TWO": ("US90187B8046","NYSE","2026-08-25","12.00",None,None,
            SEC+"1465740/000110465926100622/tm2621794d1_8k.htm"),
    "WBS": ("US9478901096","NYSE","2026-08-20","48.75","2.0548","Santander ADS",
            SEC+"801337/000087666126000696/ruleprovisionnotice.htm"),
}
LAST_TRADE = {"MGIC":"2026-02-23", "GIFI":"2026-01-16"}


def classify(code, row):
    isin, venue, effective, cash, ratio, successor, source = EVENTS[code]
    require((row["population"],row["isin"],row["venue"],row["exit_review"]) ==
            ("delisted",isin,venue,True), "Different inactive listing")
    last = date.fromisoformat(row["last_positive_observation"])
    require(last > date(2025,12,31) and row["observed_after_window"] is True,
            "Missing later observations")
    kind = ("mixed" if cash and ratio else "cash" if cash else "shares")
    notes = []
    event = dict(kind=kind, effective=effective, cash_usd=cash, successor=successor,
                 successor_units=ratio, sources=[source])
    if code=="AZN_old":
        event["kind"]="depositary_conversion"
        event["sources"].append("https://www.astrazeneca.com/content/dam/az/PDF/2025/"
                                "FAQs-for-shareholders-in-relation-to-the-proposals-set-out-in-the-Circular.pdf#page=12")
        notes.append("Verify ADS cancellation, ordinary share delivery and fractions.")
    if code=="MOGO":
        event.update(kind="ticker_change",name_change="2025-12-29")
        notes.append("Mogo became Orion Digital. Confirm the ORIO mapping before joining prices.")
    if code=="CADE":
        event["predecessor"] = dict(effective="2021-10-29", old="Cadence Bancorporation",
            survivor="BancorpSouth Bank", survivor_change="BXS to CADE", predecessor_ratio="0.70",
            source=SEC+"1614184/000114036121035867/brhc10030203_8k.htm")
        notes.append("The predecessor exchanged into a surviving bank that took its ticker. Verify both listings.")
    if code in LAST_TRADE and last.isoformat()!=LAST_TRADE[code]:
        notes.append("Last positive bar differs from the exchange last trading date.")
    if last > date.fromisoformat(effective) or (code=="MOGO" and last.isoformat()==effective):
        notes.append("Legacy address contains observations after the change. Check vendor aliasing.")
    in_window = [event[k] for k in ("name_change",) if k in event and event[k]<="2025-12-31"]
    if "predecessor" in event and event["predecessor"]["effective"]<="2025-12-31":
        in_window.append(event["predecessor"]["effective"])
    return dict(code=code,isin=isin,venue=venue,last_positive=last.isoformat(),
                in_window_identity_events=in_window,
                exchange_last_trade=LAST_TRADE.get(code),event=event,notes=notes,
                known_on=None,settlement=None,bookable=False)


def review(path=REPORT):
    raw = _read(path, 32<<20)
    require(digest(raw)==SHA,"Unexpected stock screen")
    report=json.loads(raw)
    require(report["window"]==dict(start_year=2021,end_year=2025) and
            report["eligible_for_backtest"] is report["research_authorized"] is False,
            "Wrong review window")
    inactive={c:r for c,r in report["rows"].items() if r["population"]=="delisted"}
    require(inactive.keys()==EVENTS.keys(), "Changed inactive cohort")
    rows=[classify(c,inactive[c]) for c in sorted(inactive)]
    return dict(schema=1,stock_sha256=SHA,window=report["window"],rows=rows,
        summary=dict(addresses=len(rows),types=Counter(r["event"]["kind"] for r in rows),
                     after_window=sum(r["event"]["effective"]>"2025-12-31" for r in rows),
                     in_window_identity_reviews=sum(bool(r["in_window_identity_events"]) for r in rows),
                     verified_settlements=0),research_authorized=False,eligible_for_backtest=False)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details",action="store_true")
    parser.add_argument("--report",type=Path,default=REPORT)
    args=parser.parse_args()
    result=review(args.report)
    print(json.dumps(result if args.details else result["summary"],sort_keys=True))
