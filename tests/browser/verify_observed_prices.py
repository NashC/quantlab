"""Independent checks from endpoint closes, frozen ranks and B3 fixed-width records."""
import json
from math import ulp
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import duckdb

root, folder = map(Path,sys.argv[1:])
meta = json.loads((root/"execution.json").read_bytes())
observed = json.loads((folder/"observed43.json").read_bytes())
exchange = json.loads((folder/"exchange43.json").read_bytes())
with duckdb.connect() as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("gold")
    for market, report in observed["markets"].items():
        days = meta["markets"][market]["days"]
        db.read_parquet(str(root/f"{market}.parquet")).create_view("t",replace=True)
        prices = {(key,i):Decimal(str(px)) for key,i,px in db.sql("select id,i,px from t").fetchall()}
        spans = {(key,j):i for key,j,i,_,_ in report["intervals"]}
        end = {i:next((j for j in range(i+1,len(days)) if days[j][:7]!=d[:7]),len(days)-1)
               for i,d in enumerate(days) if i and days[i-1][:7]!=d[:7]}
        expected = set()
        for key,k in db.execute("select id,k from gold where market=? and cash_flag='' and isin_lines=1",[market]).fetchall():
            stop = end[k]
            if (key,k) not in prices or (key,stop) not in prices:
                continue
            cursor = k
            jumped = False
            while cursor<stop:
                if (key,cursor+1) in prices:
                    cursor += 1
                elif (key,cursor) in spans:
                    jumped = True
                    cursor = spans[key,cursor]
                else:
                    break
            if jumped and cursor==stop:
                expected.add((key,days[k],days[stop]))
        for bucket in ("monthly_candidates","basis_review"):
            for r in report[bucket]:
                key,start,stop = r["id"],r["fill"],r["end"]
                expected.remove((key,start,stop))
                change = prices[key,days.index(stop)]/prices[key,days.index(start)]-1
                error = abs(float(change)-r.get("period_return",r.get("compounded")))
                assert (error<1e-10)==(bucket=="monthly_candidates")
        assert not expected
        print(market,len(report["monthly_candidates"]),len(report["basis_review"]))

    days = meta["markets"]["SA"]["days"]
    prices = {(k,days[i]):px for k,i,px in db.read_parquet(str(root/"SA.parquet")).project("id,i,px").fetchall()}
    for year,file in [("2019",folder.parent/"verified-review/B3.zip"),("2020",folder/"prices/B3-2020.zip")]:
        lookup = {}
        for key,code,isin,fill in db.execute("""select id,code,isin,fill from gold where market='SA'
                and currency='BRL' and year(fill)=? and isin_lines=1 and cash_flag=''""",[int(year)]).fetchall():
            lookup[code,isin,str(fill)[:7]] = key
        found = {}
        with ZipFile(file) as z, z.open(z.namelist()[0]) as f:
            for line in f:
                if not line.startswith(b"01") or line[24:27]!=b"010":
                    continue
                d = line[2:10].decode()
                day = f"{d[:4]}-{d[4:6]}-{d[6:]}"
                key = lookup.get((line[12:24].decode().strip(),line[230:242].decode(),day[:7]))
                if key is not None and int(line[152:170]):
                    found[key,day] = int(line[108:121])
        counts = Counter()
        for (_,_,month),key in lookup.items():
            for day in days:
                if day[:7]!=month:
                    continue
                px = prices.get((key,day))
                close = found.get((key,day))
                counts["no exact symbol and ISIN quote" if close is None else
                       "strict gap with exchange trade" if px is None else
                       "same close" if abs(Decimal(str(px))*100-close)<=200*Decimal(ulp(px)) else "basis review"] += 1
        assert counts==exchange["years"][year]["checks"]
        print(year,counts)
