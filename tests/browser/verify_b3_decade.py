"""Independent B3 verification by calendar month, integer cents and exchange field positions."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import json
import sys
from zipfile import ZipFile

import duckdb

root, report, *archives = map(Path,sys.argv[1:])
years=json.loads(report.read_bytes())["years"]
days=json.loads((root/"execution.json").read_bytes())["markets"]["SA"]["days"]
assert len(archives)==len(years)==10
with duckdb.connect() as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("g")
    db.read_parquet(str(root/"SA.parquet")).create_view("t")
    rows=db.execute("""
        select d.day,g.id,g.code,g.isin,t.px
        from unnest(?) with ordinality d(day,n)
        join g on left(d.day,7)=strftime(g.fill,'%Y-%m') and d.n>g.k
        left join t on t.id=g.id and t.i=d.n-1
        where g.market='SA' and g.currency='BRL' and g.isin_lines=1
          and g.cash_flag='' and length(g.isin)=12
        """,[days]).fetchall()
total=Counter()
for year,path in zip(range(2011,2021),archives):
    expected=years[str(year)]
    wanted={(day.replace("-",""),code,isin):(k,px) for day,k,code,isin,px in rows
            if day.startswith(str(year))}
    assert len(wanted)==expected["observations"]
    found={}
    with ZipFile(path) as z, z.open(f"COTAHIST_A{year}.TXT") as records:
        for raw in records:
            if raw[:2]!=b"01" or raw[24:27]!=b"010":
                continue
            key=(raw[2:10].decode(),raw[12:24].decode().strip(),raw[230:242].decode())
            if key in wanted:
                assert key not in found and int(raw[210:217])==1
                found[key]=(int(raw[108:121]),int(raw[152:170]))
    tally=Counter()
    exceptions={(k,d):label for k,d,label,*_ in expected["exceptions"]}
    for key,(k,px) in wanted.items():
        day=key[0]
        if key not in found:
            label="no exact symbol and ISIN quote"
        elif not found[key][1]:
            label="no exchange trade"
        elif px is None:
            label="strict gap with exchange trade"
        elif abs(Decimal(str(px))*100-found[key][0])<Decimal("0.000001"):
            label="same close"
        else:
            label="basis review"
        tally[label]+=1
        assert exceptions.pop((k,f"{day[:4]}-{day[4:6]}-{day[6:]}"),"same close")==label
    assert not exceptions and tally==expected["checks"]
    total.update(tally)
print(sum(total.values()),total)
