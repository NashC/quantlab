"""Offline feed-scale diagnostic. Never queried by the eligibility or return engine."""
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sys

import duckdb
from quantlab.discrepancy_causes import RETURNS
from quantlab.normalization_review import dates,h
from quantlab.qualified_replay import checked,require
from quantlab.rotation_dates import sessions

EVENT="2019-12-02"


def verify(base):
    checked(base/"canonical-v3",RETURNS)
    prices={}
    with duckdb.connect() as db, closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as src:
        db.read_parquet(str(base/"canonical-v3/feeds.parquet")).create_view("feeds")
        feeds=db.execute("""SELECT code,id,price_hash,split_id,split_hash,div_id,div_hash
            FROM feeds WHERE market='US' AND code IN ('TVIX','TVIXF')""").fetchall()
        require(len(feeds)==2,"Unexpected feeds")
        for code,rid,pin,sid,split,did,cash in feeds:
            for job,index,digest in (("eod",rid,pin),("splits",sid,split),("div",did,cash)):
                name,blob=src.execute("SELECT job,original_zlib FROM responses WHERE rowid=?",[index]).fetchone()
                require(name==job+" US "+code,"Different receipt")
                rows=json.loads(h.inflate(blob,digest),parse_float=Decimal)
                if job=="eod":
                    prices[code]={r["date"]:r for r in rows}
                    require(len(prices[code])==len(rows),"Duplicate date")
                elif job=="splits":
                    require([r["split"] for r in rows if r["date"]==EVENT]==["1.000000/10.000000"],
                            "Split terms changed")
                else:
                    require(all(r["date"]!=EVENT for r in rows),"Unexpected ex-date")
    days=sessions(dict(start_year=2019,end_year=2020))
    i=days.index(EVENT)
    for window,factor in ((days[i-63:i],100),(days[i:i+63],1)):
        for day in window:
            left,right=prices["TVIX"][day],prices["TVIXF"][day]
            require(left["volume"]==right["volume"]>0 and all(
                abs(factor*left[k]-right[k])<=Decimal(".005") for k in ("open","high","low","close")),
                "Scale comparison failed "+day)
        print(window[0],window[-1],len(window),factor)
    for code,feed in prices.items():
        print(code,feed[EVENT]["close"]/(10*feed[days[i-1]]["close"])-1)


if __name__=="__main__":
    verify(Path(sys.argv[1]))
