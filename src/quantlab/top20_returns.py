"""Rebuild daily ETF returns from original cash, split terms and unadjusted prices."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from decimal import Decimal
from fractions import Fraction
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import archive_catalog, coverage_review, quality_snapshot as snap
from quantlab import rotation_dates, world_trade_dates
from quantlab import canonical_math
from quantlab.codec import json_bytes
from quantlab.historian import require


UPRO = {
    "2011-02-25": "https://www.sec.gov/Archives/edgar/data/1415311/000119312511040251/dex991.htm",
    "2018-05-24": "https://infomemo.theocc.com/infomemos?number=43045",
}


def ratio(terms):
    new, old = (Decimal(x) for x in terms.split("/"))
    require(new.is_finite() and old.is_finite() and min(new, old)>0 and new!=old, "Invalid split")
    return Fraction(new)/Fraction(old)


def factors(previous, close, cash=0, split=Fraction(1)):
    """Gross factors with ex-date reinvestment and a backward adjustment diagnostic."""
    previous, close, cash = map(Fraction, (previous,close,cash))
    require(previous>0 and close>0 and cash>=0 and split>0, "Invalid return input")
    require(not cash or split==1, "Simultaneous cash and split need a unit review")
    backward = split*close/(previous-cash) if previous>cash else None
    return canonical_math.gross(previous,close,cash,split), backward


def actions(days, events):
    result = {}
    for day, kind, value, unit in events:
        i = bisect_left(days,day)
        if not (0<i<len(days)):
            continue
        if day!=days[i] or i in result:
            result[i] = ("ambiguous",None)
        elif kind=="cash":
            result[i] = ((kind,Fraction(value)) if value and value>0 and unit=="USD"
                         else ("invalid_cash",None))
        else:
            require(kind=="split","Unexpected event type")
            result[i] = (kind,ratio(value))
    return result


def load(db, codes, days):
    pins = defaultdict(dict)
    bars, events = defaultdict(dict),defaultdict(list)
    bounds = (codes,days[0],days[-1])
    for code,kind,sha,count in db.execute("""SELECT code,kind,sha256,source_rows FROM receipts
        WHERE market='US' AND kind IN ('eod','div','splits') AND code IN (SELECT unnest(?))""",[codes]).fetchall():
        require(kind not in pins[code],"Duplicate receipt")
        pins[code][kind] = dict(sha256=sha,count=count)
    require(all(set(pins[c])=={"eod","div","splits"} for c in codes),"Missing receipt")
    calendar = set(days)
    for c,d,p,a,ok in db.execute("""SELECT code,session::VARCHAR,close_price,adjusted_close,
            low>0 AND low<=open_price AND low<=close_price AND high>=open_price AND high>=close_price AND volume>0
        FROM receipts JOIN prices USING(id) WHERE kind='eod' AND market='US'
        AND code IN (SELECT unnest(?)) AND session BETWEEN ? AND ?""",bounds).fetchall():
        require(d in calendar and d not in bars[c],"Duplicate or off-calendar bar")
        bars[c][d] = (p if ok else None, a if a and a>0 else None)
    for kind,table,field,src in (("cash","distributions","original_amount,currency","div"),
                                 ("split","splits","terms,NULL","splits")):
        for c,d,v,u in db.execute(f"""SELECT code,ex_date::VARCHAR,{field}
            FROM receipts JOIN {table} USING(id) WHERE market='US' AND kind='{src}'
            AND code IN (SELECT unnest(?)) AND ex_date>? AND ex_date<=?""",bounds).fetchall():
            events[c].append((d,kind,v,u))
    return pins,bars,events


def rounding_possible(previous, current, gross):
    # Conditional diagnostic. Both adjusted endpoints must be on the 4dp grid.
    if any(p*10000!=int(p*10000) for p in (previous,current)):
        return False
    half=Fraction(1,20000)
    return abs(Fraction(current)-gross*Fraction(previous))<=half*(1+gross)


def reconstruct(code,days,bars,events,required):
    observed = actions(days,events)
    first = min(bars)
    start = min(days.index(first),min(required))
    chain = vendor_chain = Fraction(1)
    selected, all_days = Counter(),Counter()
    rows=[]
    for i in range(start+1,len(days)):
        prev,day = days[i-1],days[i]
        a,b = bars.get(prev,(None,None)),bars.get(day,(None,None))
        active = i in required and i-1 in required
        kind,value = observed.get(i,("ordinary",0))
        issue = ""
        econ = adjusted = gap = backgap = corrected = None
        if not a[0] or not b[0]:
            issue = "missing_raw_pair"
        elif value is None:
            issue = kind
        else:
            cash = value if kind=="cash" else 0
            split = value if kind=="split" else Fraction(1)
            econ,back = factors(a[0],b[0],cash,split)
            if code=="UPRO" and day in UPRO:
                require(kind=="split" and split==Fraction(959692,319897),"Recheck UPRO terms")
                corrected = factors(a[0],b[0],split=Fraction(3))[0]
            if a[1] and b[1]:
                adjusted = Fraction(b[1])/Fraction(a[1])
                gap = (adjusted-econ)*10000
                backgap = (adjusted-back)*10000 if back else None
                if abs(gap)>1:
                    if backgap is not None and abs(backgap)<=1:
                        issue = "backward_within_bp"
                    elif kind=="ordinary" and rounding_possible(a[1],b[1],econ):
                        issue = "adjusted_rounding_possible"
                    else:
                        issue = "unexplained_over_bp"
            else:
                issue = "missing_adjusted_pair"
        if chain is not None:
            chain = chain*econ if econ else None
        if vendor_chain is not None:
            vendor_chain = vendor_chain*adjusted if adjusted else None
        for tally in ([all_days,selected] if active else [all_days]):
            tally.update(dict(pairs=1,reconstructed=int(econ is not None),compared=int(gap is not None),
                              over_bp=int(gap is not None and abs(gap)>1),cash=int(kind=="cash"),
                              split=int(kind=="split"),terms_review=int(corrected is not None)))
            if issue:
                tally[issue]+=1
        rows.append(dict(code=code,prior=prev,session=day,selected=int(active),action=kind,
                   action_value=str(value) if value else "",raw_prior=a[0],raw_close=b[0],
                   adjusted_prior=a[1],adjusted_close=b[1],
                   return_raw=float(econ-1) if econ else None,
                   return_adjusted=float(adjusted-1) if adjusted else None,
                   gap_bp=float(gap) if gap is not None else None,
                   backward_gap_bp=float(backgap) if backgap is not None else None,
                   documented_delta_bp=float((corrected-econ)*10000) if corrected else None,
                   evidence=UPRO[day] if corrected else "",issue=issue))
    return rows,dict(code=code,first=days[start],last=days[-1],all=all_days,selected=selected,
                economic_factor=float(chain) if chain else None,
                vendor_factor=float(vendor_chain) if vendor_chain else None)


def build(folder,key,root):
    manifest = snap.verify(folder,key)
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    names,windows,_ = coverage_review.demand(folder,days)
    codes = sorted(names,key=lambda c:(-names[c][-1],c))[:20]
    require(names["UPRO"][1]=="US74347X8645","Unexpected UPRO identity")
    with archive_catalog.verified_snapshot(world_trade_dates.DEFAULT_DATABASE,
            world_trade_dates.DEFAULT_QUALITY) as (db,(checkpoint,_)):
        require(checkpoint==manifest["checkpoint"],"Archive changed")
        pins,bars,events = load(db,codes,days)
    reports = []
    with (root/"returns.csv").open("x",newline="") as daily,(root/"exceptions.csv").open("x",newline="") as flagged:
        for c in codes:
            rows,summary = reconstruct(c,days,bars[c],events[c],windows[c])
            if not reports:
                out = csv.DictWriter(daily,fieldnames=list(rows[0]))
                exc = csv.DictWriter(flagged,fieldnames=list(rows[0]))
                out.writeheader()
                exc.writeheader()
            reports.append(summary)
            out.writerows(rows)
            exc.writerows(row for row in rows if row["issue"] or row["evidence"])
    snap.verify(folder,key)
    totals = {k:sum((r[k] for r in reports),Counter()) for k in ("all","selected")}
    result = dict(snapshot=key,receipts=pins,funds=reports,totals=totals,certified=False,
                  independent_sources=False,files={f:snap.sha(root/f) for f in ("returns.csv","exceptions.csv")})
    (root/"reconstruction.json").write_bytes(json_bytes(result))
    return totals


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release",type=Path)
    parser.add_argument("key")
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    os.umask(0o077)
    parent=snap.destination(args.output.parent)
    target=parent/args.output.name
    require(not target.exists() and not target.is_symlink(),"Choose a fresh output path")
    with TemporaryDirectory(dir=parent) as tmp:
        stage=Path(tmp)/"data"
        stage.mkdir()
        totals=build(args.release.resolve(),args.key,stage)
        stage.rename(target)
    print(totals)
