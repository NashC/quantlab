"""Diagnostic gross cash reconstruction only. Never supply execution prices."""
from collections import Counter
import csv
import math
from quantlab.gold_lab import checked

BASE="de44e31ef917fe623fc9ce8730d48d214a286c98f0ada45fa7b7d75330f3b83b"


def reconstruct(px,prior,amount,vendor):
    if not all(type(x) in (float,int) for x in (px,prior,amount,vendor)):
        return None
    if not all(math.isfinite(x) and x>0 for x in (px,prior,amount)) or amount>.05*prior:
        return None
    r=(px+amount)/prior-1
    if not math.isfinite(vendor) or not -1<r<1 or abs(vendor-r)>.0005:
        return None
    return r


def gaps(db,scope,market,review,baseline,marks):
    checked(baseline,BASE)
    with baseline.open() as f:
        needs=Counter((int(r["id"]),r["day"],r["code"]) for r in csv.DictReader(f)
                      if r["market"]==market and r["status"]=="mark")
    db.read_parquet(str(review/"sensitivity.parquet")).create_view("diagnostic",replace=True)
    rows=db.execute("""select d.id, d.ex_date::date, d.i, d.px,d.prior_px,d.amount,d.vendor_return,
        p.px,t.px from diagnostic d left join tape p on p.id=d.id and p.i=d.i-1
        left join tape t on t.id=d.id and t.i=d.i where d.market=?""",[market]).fetchall()
    candidates={}
    for key,day,i,px,prior,amount,vendor,anchor,trade in rows:
        pair=(key,str(day))
        if pair in candidates:
            raise ValueError("Ambiguous cash reconstruction")
        value=reconstruct(px,prior,amount,vendor)
        ok=(0<i<len(scope["days"]) and scope["days"][i]==str(day)
            and anchor==prior and trade is None and i<=scope["last"].get(str(key),-1)
            and (key,i) not in marks)
        candidates[pair]=(i,value if ok else None)
    for (key,day,code),hits in sorted(needs.items()):
        status="No reviewed cash candidate"
        if (key,day) in candidates:
            i,value=candidates[key,day]
            status="Outside diagnostic limits"
            if value is not None:
                status="Cash sensitivity only"
                marks[key,i]=value
        yield market,key,code,day,hits,status
