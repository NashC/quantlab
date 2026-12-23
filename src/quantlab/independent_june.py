"""Check disputed June SPDR distributions at issuer precision without replacing data."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
import json
from pathlib import Path

from quantlab import historian, pilot_projection as pilot, history_sources
from quantlab.codec import digest, json_bytes
from quantlab.explore_inputs import _read
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.historian import require

URL = "https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx"
WORKBOOK = "7012b78bb2fea80ba3c341f571c26e22a90f60923a94cabfcf6ed2c900efdc3a"
SHARED = "03cfe70296f0f717bb770918dea9c50b25ac5d97464e773005d8d60435e7536c"
REPORT = "4cdb2d8db1e282aff16f5ce1ef759201e2cc3326378ef838603f2cce3c118acf"
# Archive worksheet 1, column C. Ticker alone is insufficient.
CUSIP = dict(DWX="78463X772",EWX="78463X756",FEZ="78463X202",WDIV="78463X459",
             DGT="78464A706",EDIV="78463X533",GWX="78463X871",GXC="78463X400",
             INKM="78467V202",RLY="78467V103",RWX="78463X863")


def compare(code, day, listing, rows, bars, cash, payable):
    isin = listing["Isin"]
    require(listing["Code"]==code and listing["Currency"]=="USD" and listing["Type"]=="ETF"
            and len(isin)==12 and isin[:2]=="US" and isin[2:11]==CUSIP[code], "Issuer identity mismatch")
    events = [r for r in rows if r["date"]==day]
    require(len(events)==1 and events[0]["currency"]=="USD", "Ambiguous cash event")
    original = Decimal(events[0]["unadjustedValue"])
    prior, current = bars
    p, q = Decimal(prior["close"]), Decimal(current["close"])
    require(current["date"]==day and prior["date"]<day and
            0<cash<min(p,q) and 0<original<min(p,q), "Invalid price or cash basis")
    require(all(Decimal(r["adjusted_close"])>0 for r in bars) and payable>=day,
            "Invalid adjusted prices or issuer payment date")
    with localcontext() as ctx:
        ctx.prec = 48
        observed = Decimal(current["adjusted_close"])/Decimal(prior["adjusted_close"])
        def residual(amount):
            return min(abs(observed-(q+amount)/p), abs(observed-q/(p-amount)))*10000
        require(residual(original)>1,"Original discrepancy did not reproduce")
        return dict(code=code,day=day,isin=isin,issuer=cash,archived=original,
                    within_half_mill=abs(cash-original)<=Decimal("0.0005"), exact=cash==original,
                    payable=payable,payment_agrees=events[0].get("paymentDate")==payable,
                    original_bp=residual(original),issuer_bp=residual(cash),
                    issuer_cash_resolves=residual(cash)<=1,
                    current_close_bp=abs(observed-q/p/(1-cash/q))*10000)


def review(folder, workbook):
    def pinned(path, sha):
        raw = _read(path,32<<20)
        require(digest(raw)==sha, "Different evidence")
        return raw
    shared = json.loads(pinned(folder/"shared-breaches-v1.json",SHARED))
    report = json.loads(pinned(folder/"adjustments.json",REPORT))
    cp = report["source"]["checkpoint"]
    require(shared["report_sha256"]==REPORT and cp["responses"]==pilot.COUNT and
            cp["receipt_lineage_sha256"]==pilot.LINEAGE, "Different receipt history")
    days = {r["day"] for r in shared["summary"]["clusters"] if r["day"][5:7]=="06"}
    cohort = sorted((code,d) for code,r in shared["details"].items() for d,v in r["breaches"].items()
                    if d in days and v["kind"]=="cash_date")
    payments = {}
    cash = history_sources.state_street_cash(pinned(workbook,WORKBOOK),symbols=CUSIP,
                                              payment_dates=payments,components={})
    jobs = {"active US","delisted US"} | {f"{k} US {c}" for k in ("eod","div","splits") for c in CUSIP}
    with closing(historian.connection(historian.ROOT/"2026-12-13.sqlite")) as db:
        selected = pilot.checked_subset(db,jobs,pilot.COUNT,pilot.LINEAGE)
    def read(job):
        row = selected[job]
        return historian.original(row[-1],row[2])
    directory = read("active US")+read("delisted US")
    previous = {}
    for day in days:
        end = datetime.fromisoformat(day).date()
        start = end - timedelta(days=14)
        from quantlab.calendar import xnys
        sessions = xnys(start,end).sessions_in_range(start,end)
        require(sessions[-1].date()==end and len(sessions)>=2, "Invalid distribution session")
        previous[day] = sessions[-2].date().isoformat()
    results = []
    for code,day in cohort:
        if code not in CUSIP:
            continue
        listing, = [r for r in directory if r.get("Code")==code]
        require(not any(r["date"]==day for r in read("splits US "+code)), "Split basis review")
        pair = [r for r in read("eod US "+code) if r["date"] in (day,previous[day])]
        require(sorted(r["date"] for r in pair)==[previous[day],day], "Missing prior close")
        payable = datetime.strptime(payments[code][day],"%m/%d/%Y").date().isoformat()
        results.append(compare(code,day,listing,read("div US "+code),sorted(pair,key=lambda x:x["date"]),
                               cash[code][day],payable))
    summary = dict(cluster_cash=len(cohort),checked=len(results),unverified=len(cohort)-len(results),
                   **{k:sum(r[k] for r in results) for k in
                      ("exact","within_half_mill","payment_agrees","issuer_cash_resolves")},
                   diagnostic_current_close_fits=sum(r["current_close_bp"]<=1 for r in results))
    return dict(summary=summary, cases=results, source=URL, workbook_sha256=WORKBOOK,
                report_sha256=REPORT, shared_sha256=SHARED, research_authorized=False, corrections=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details",action="store_true")
    args=parser.parse_args()
    result=review(DEFAULT_ROOT/"archive-followup-11653a0",
                  Path.home()/".quantlab/history/issuers-20261212/distributions.xlsx")
    print(json_bytes(result if args.details else result["summary"]).decode())
