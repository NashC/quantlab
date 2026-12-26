"""Reconcile the next two ETF distributions offline. No tape or eligibility writes."""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import csv
import json
from io import StringIO

import duckdb

from quantlab.gold_etf_quote_check import read_checked
from quantlab.gold_quarter_lab import checked, PARENT, require

EVENTS = {
    "CURE": (4750,"2013-12-11","2013-12-12",4,"0.856860",
             "cd94299a3dbe605e496ea4be14bdc2a4c0aff726c4ea9cc84050aec14ac46a99"),
    "ASHR": (1315,"2015-12-15","2015-12-16",1,"8.429",
             "a3ec414ee1608a8763b6cd86cfe8394a17a8ff6909d94cfd25364ed46d27281b"),
}


def pair(source,code):
    _,prior,day,factor,_,digest = EVENTS[code]
    rows = list(csv.DictReader(StringIO(read_checked(source/(code+".csv"),digest))))
    dates = [r["Date"] for r in rows]
    i = dates.index(day)
    require(i>0 and dates[i-1]==prior and dates==sorted(set(dates)) and dates[-1]=="2020-04-01")
    closes = []
    for row in rows[i-1:i+1]:
        raw = Decimal(row["Close"])*factor
        cent = raw.quantize(Decimal(".01"))
        require(cent>0 and int(row["Volume"])>0 and abs(cent-raw)<Decimal(".00001"))
        closes.append(cent)
    return closes


def reconcile(package,breadth,source):
    path=package/"execution.json"
    checked(path,PARENT)
    days=json.loads(path.read_bytes())["markets"]["US"]["days"]
    report={}
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(breadth/"bars-*.parquet")).create_view("bars")
        db.read_parquet(str(breadth/"actions.parquet")).create_view("actions")
        for code,(key,prior,day,factor,amount,digest) in EVENTS.items():
            i=days.index(day)
            require(days[i-1]==prior)
            rows=db.execute("select i,px,volume,status from bars where id=? and i between ? and ? order by i",
                            [key,i-1,i]).fetchall()
            require([r[0] for r in rows]==[i-1,i] and min(r[2] for r in rows)>0 and rows[1][3]==10)
            actions=db.execute("""select kind,amount,events,wrong_unit,ex_date,receipt from actions
                                   where id=? and i=?""",[key,i]).fetchall()
            require(len(actions)==1)
            kind,total,n,wrong,ex,receipt=actions[0]
            require(kind=="cash" and n==1 and wrong is False and str(ex)==day and receipt>0)
            cash=Decimal(amount)
            require(cash.quantize(Decimal(".001"),rounding=ROUND_HALF_UP)==Decimal(str(total)))
            splits=db.execute("""select ex_date,amount,events,wrong_unit from actions where id=?
                               and kind='split' and i>? and ex_date<='2020-04-01'""",[key,i]).fetchall()
            require([(str(d),r,n,w) for d,r,n,w in splits]==
                    ([("2015-05-20",4,1,False)] if factor==4 else []))
            before,after=pair(source,code)
            delta=[Decimal(str(r[1]))-p for r,p in zip(rows,[before,after])]
            require(delta==([Decimal("-.0001"),0] if code=="CURE" else [0,0]))
            gains=Decimal("6.75935")+Decimal("1.34146") if code=="ASHR" else cash
            report[code]=dict(key=key,day=day,source_sha256=digest,receipt=receipt,
                              closes=[str(before),str(after)],archive_minus_source=list(map(str,delta)),
                              total_cash=amount,gains=str(gains),unclassified=str(cash-gains),
                              indicative_return=float((after+cash-before)/before),
                              qualified=False,execution_authorized=False)
    return report


if __name__=="__main__":
    import sys
    print(json.dumps(reconcile(*map(Path,sys.argv[1:])),indent=2))
