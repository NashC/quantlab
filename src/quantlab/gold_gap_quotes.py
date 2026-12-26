"""Screen a pinned gap list for independent Korean close evidence, never fill trades."""
import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import time
from tempfile import NamedTemporaryFile

import duckdb
from quantlab.gold_lab import checked
from quantlab.gold_documents import cached
from quantlab.gold_price_sources import assess, korea
from quantlab.gold_reviewed import PARENT


def run(package,gaps,out,fetch=False):
    checked(package/"execution.json",PARENT)
    checked(gaps,"a91653b381383b92193b0d3c0cfca433771cfd4eca9b7da55eade45bd7d3fdac")
    meta=json.loads((package/"execution.json").read_bytes())
    markets=meta["markets"]
    checked(package/"gold.parquet",meta["signals"])
    out.mkdir(exist_ok=True,mode=0o700)
    with gaps.open() as f:
        rows=sorted(csv.DictReader(f),key=lambda r:-int(r["paths"]))
    with duckdb.connect() as db, NamedTemporaryFile("w",dir=out,delete=False) as f:
        signals=db.read_parquet(str(package/"gold.parquet"))
        signals.create_view("signals")
        identities=set(db.sql("select distinct market,id,code from signals where market in ('KO','KQ')").fetchall())
        writer=csv.writer(f)
        writer.writerow("market id code day paths status close volume url digest retrieved".split())
        for market in ("KO","KQ"):
            path=package/(market+".parquet")
            checked(path,markets[market]["sha256"])
            db.read_parquet(str(path)).create_view("tape",replace=True)
            days=markets[market]["days"]
            seen=set()
            for row in rows:
                if row["market"]!=market:
                    continue
                code,day=row["code"],row["day"]
                if (market,int(row["id"]),code) not in identities or not re.fullmatch("[0-9]{6}",code):
                    raise ValueError("Unexpected local symbol")
                if (code,day) in seen:
                    raise ValueError("Ambiguous quote request")
                seen.add((code,day))
                d=date.fromisoformat(day)
                if d>date(2020,12,31):
                    raise ValueError("Outside discovery")
                lo,hi=d-timedelta(days=8),min(d+timedelta(days=8),date(2020,12,31))
                url=(f"https://api.finance.naver.com/siseJson.naver?symbol={code}&requestType=1"
                     f"&startTime={lo:%Y%m%d}&endTime={hi:%Y%m%d}&timeframe=day")
                file=out/f"{code}-{day}.txt"
                i=days.index(day)
                px=dict(db.execute("select i,px from tape where id=? and i between ? and ?",
                                   [int(row["id"]),i-1,i+1]).fetchall())
                close=volume=digest=stamp=""
                try:
                    if fetch and not file.exists():
                        time.sleep(1)
                    raw=cached(file,url,fetch,40000)
                    digest=sha256(raw).hexdigest()
                    stamp=datetime.fromtimestamp(file.stat().st_mtime,timezone.utc).isoformat()
                    quotes=korea(raw)
                    if any(not lo<=x<=hi for x in quotes):
                        raise ValueError("Quote outside request")
                    close,volume=quotes.get(d,("",""))
                    if close and (close<=0 or volume<0):
                        raise ValueError("Invalid market observation")
                    status=assess(dict(row,prior=px.get(i-1),close=px.get(i),next=px.get(i+1)),quotes,days)
                except subprocess.SubprocessError:
                    fetch=False
                    status="fetch stopped"
                except (ValueError,TypeError,OSError):
                    status="missing or invalid evidence"
                writer.writerow([market,row["id"],code,day,row["paths"],status,close,volume,url,digest,stamp])
    Path(f.name).replace(out/"quotes.csv")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("package","gaps","out"):
        parser.add_argument(arg,type=Path)
    parser.add_argument("--fetch",action="store_true")
    run(**vars(parser.parse_args()))
