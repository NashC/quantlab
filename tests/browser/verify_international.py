"""Rebuild monthly wealth directly from dated strict observations and cash receipts."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

import duckdb

root,wide=map(Path,sys.argv[1:])
report=json.loads((wide/'dividend-expansion73.json').read_bytes(),parse_float=D)
manifest=(root/'execution.json').read_bytes()
assert sha256(manifest).hexdigest()==report["source"]
markets=json.loads(manifest)["markets"]
assert set(report["paths"])==set(markets)-{"US","TO"}
totals=Counter()
payments=set()
with duckdb.connect() as db:
    db.read_parquet(str(wide.parent.parent/"cash-reconciliation/sensitivity.parquet")).create_view("s")
    for market,paths in report["paths"].items():
        scope=markets[market]
        days=scope["days"]
        tape=root/(market+".parquet")
        assert sha256(tape.read_bytes()).hexdigest()==scope["sha256"]
        db.read_parquet(str(tape)).create_view("t",replace=True)
        strict={(k,i):D(str(r)) for k,i,r in db.sql("select id,i,ret from t").fetchall()}
        assert len(strict)==db.sql("select count(*) from t").fetchone()[0]
        seen=set()
        for x in paths:
            key=x["id"]
            a,b=days.index(x["start"]),days.index(x["stop"])
            assert (key,a,b) not in seen and a<b and days[b]<="2020-12-31"
            seen.add((key,a,b))
            totals[x["level"]]+=1
            if x["level"]=="review":
                assert x["wealth"] is None and x["reasons"]
                continue
            assert (key,a) in strict and (key,b) in strict
            factors={i:1+strict[key,i] for i in range(a+1,b+1) if (key,i) in strict}
            for day,source,status,receipt in x["payments"]:
                i=days.index(day)
                assert a<i<b and i not in factors and status=="matched"
                assert (market,key,i) not in payments
                payments.add((market,key,i))
                (px,prior,cash,ref),=db.execute("""select px,prior_px,amount,receipt from s
                    where market=? and id=? and i=? and ex_date=?""",[market,key,i,day]).fetchall()
                assert ref==receipt and 0<cash<prior
                factors[i]=(D(str(px))+D(str(cash)))/D(str(prior))
            wealth=D(1)
            for i in range(a+1,b+1):
                wealth*=factors[i]
            assert abs(wealth-x["wealth"])<D("1e-10")
assert totals=={"issuer":20,"archive":537,"review":152}
print(totals,len(payments),"distinct payments")
