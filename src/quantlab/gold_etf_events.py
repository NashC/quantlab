"""Frozen ETF action evidence for the isolated-gap review. No return replacement."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

import duckdb

from quantlab.gold_quarter_lab import PARENT, checked, require

DIGEST = "83df21fc1c1d54bba24d216024fed9dd7c45f32abade695c278bf390020907ca"
# Reference amounts keep published precision and share basis.
REFERENCES = {
    ("TNA","2013-12-12"): ("1.187180",3,"Short-term capital gain",
        "https://www.miaxglobal.com/sites/default/files/alert-files/TNA%20Distribution-33713.pdf"),
    ("RXL","2011-09-21"): ("0.11808",5,"Original cash · adjusted amount 0.00738",
        "https://www.dividendvision.com/assets/tickers?ticker=RXL"),
    ("SPY","2015-12-18"): ("1.21155",5,"Distribution","https://app.tiingo.com/spy/dividends"),
    ("SPY","2018-12-21"): ("1.435429",5,"Distribution",
        "https://www.ssga.com/library-content/announcements/etfs/au/distribution-announcement-au-en_gb-spy-20181221.pdf"),
    ("SPY","2020-03-20"): ("1.405559",5,"Distribution",
        "https://www.ssga.com/library-content/announcements/etfs/au/20200320-SPY-Distribution-Announcement.pdf"),
}


def extract(package,breadth,folder):
    from quantlab.gold_continuous_lab import assemble
    from quantlab.gold_window_gaps import window_gaps
    data = assemble(package,folder,etf=True)
    days = json.loads((package/"execution.json").read_bytes())["markets"]["US"]["days"]
    gaps = sorted({(key,days.index(day)) for group in window_gaps(data)
                   for day,_,key,_ in group["isolated"]})
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(breadth/"bars-*.parquet")).create_view("b")
        db.read_parquet(str(breadth/"actions.parquet")).create_view("a")
        db.execute("create table gaps(id integer,i integer)")
        db.executemany("insert into gaps values (?,?)",gaps)
        rows = db.sql("""select g.id,g.i,p.px,b.px,p.adj,b.adj,b.volume,b.status,
              a.kind,a.amount,a.events,a.wrong_unit,a.receipt,a.ordinal,a.ex_date
              from gaps g left join b on b.id=g.id and b.i=g.i
              left join b p on p.id=g.id and p.i=g.i-1
              left join a on a.id=g.id and a.i=g.i order by g.id,g.i""").fetchall()
    require([(r[0],r[1]) for r in rows]==gaps)
    payload = json.dumps(dict(snapshot=PARENT,batch=data["batch"],rows=rows),
                         default=str,allow_nan=False,sort_keys=True).encode()
    path = folder/"etf-events.json"
    require(sha256(payload).hexdigest()==DIGEST)
    if path.exists():
        checked(path,DIGEST)
    else:
        with path.open("xb") as f:
            f.write(payload)


def inspect(row,code,day):
    key,i,prior,close,adj0,adj,volume,status,kind,cash,n,wrong,receipt,ordinal,ex_date=row
    require(all(isfinite(v) for v in (prior,close,adj0,adj,volume)))
    require(min(prior,close,adj0,adj)>0 and volume>=0)
    if volume==0:
        require(kind is None and cash is None and status==2)
        return dict(reason="Zero volume",authorized=False)
    require(kind=="cash" and n==1 and wrong is False and ex_date==day and day<="2020-12-31" and status==10)
    require(receipt>0 and ordinal>=0 and 0<cash<prior)
    gross=(close+cash)/prior-1
    factor=close/(prior-cash)
    fits=abs(adj-adj0*factor)<=0.00005*(1+factor)
    out=dict(reason="Cash event",prior=prior,close=close,cash=cash,gap_bp=(gross-(adj/adj0-1))*10000,
             fits=fits,authorized=False)
    if (code,day) in REFERENCES:
        amount,places,label,url=REFERENCES[code,day]
        result="Basis pending"
        if places is not None:
            ref=Decimal(amount).quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP)
            result="Agrees at stated precision" if ref==Decimal(str(cash)) else "Cash mismatch"
        out.update(reference=amount,label=label,url=url,check=result)
    return out


if __name__=="__main__":
    import sys
    extract(*map(Path,sys.argv[1:]))
