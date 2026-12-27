"""B3 spot-market checks against the original annual exchange records."""
from collections import Counter
from datetime import date
from math import isfinite
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require

DIGESTS = {2011:"0cf67787cc1b77dde67a4ff1a340123ab261ce252245d24b5d32ec5b8b162359",
           2012:"98771b1248a3f19b547609ed4fd6c8da0eb396140afb6de91946db457c855465",
           2013:"b6dfb0d73181a60cc65083c2b185a1cbb0c95b87b21f873cc151515c65e47636",
           2014:"613d76f8a64c7ffba0406cb54c1fd187266f55ed8b6037cb85993b2071a5aae7",
           2015:"593f8740ec1aa87c80c54c623f1759530b6b32cdadd34a64f0fc66a529f34e35",
           2016:"ffc82a9b973cb5901e68dc11bea1bbc9bf0a2c46749e0efe5a7a89229bc0d81f",
           2017:"af6aaa85187c1d58ec6565522644066da573a7dc5b579c1d4c906ae95a2dea86",
           2018:"9d66136179d9822476c6035000167aecf2665f4396619e4d74c0011745a0c507",
           2019:"5170d3f8f079c3306424b36c2fae9b467391f8fa37d16d389f487b4c5c28edb9",
           2020:"86442168939b9da7b3cc1ec1662c333ee5ab4c75f2be1865b5bf55ba4c52168f"}


def read(path,year,ids):
    checked(path,DIGESTS[year])
    quotes = {}
    name = f"COTAHIST_A{year}.TXT"
    with ZipFile(path) as archive:
        require(archive.namelist()==[name] and archive.getinfo(name).file_size<600000000,"Invalid archive")
        with archive.open(name) as stream:
            for line in stream:
                if line[:2]!=b"01" or line[24:27]!=b"010":
                    continue
                key = ids.get((line[12:24].strip().decode(),line[230:242].decode()))
                if key is None:
                    continue
                day = date.fromisoformat(line[2:10].decode())
                require(len(line.rstrip(b"\r\n"))==245 and day.year==year and
                        line[52:56].strip()==b"R$" and int(line[210:217])==1,"Wrong price unit")
                close = int(line[108:121])
                require(0<int(line[82:95])<=close<=int(line[69:82]) and
                        (key,str(day)) not in quotes,"Invalid or duplicate quote")
                quotes[key,str(day)] = close/100,int(line[152:170])
    return quotes


def classify(quote, px):
    require(px is None or (isfinite(px) and px>0),"Invalid strict close")
    if quote is None:
        return "no exact symbol and ISIN quote"
    require(all(map(isfinite,quote)) and quote[0]>0 and quote[1]>=0, "Invalid exchange observation")
    if not quote[1]:
        return "no exchange trade"
    if px is None:
        return "strict gap with exchange trade"
    return "same close" if abs(px-quote[0])<1e-8 else "basis review"


def build(root, first, second, out, *earlier):
    require(len(earlier) in (0,2,8), "Supply 2017–18 or 2011–18 archives in year order")
    checked(root/"execution.json", PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    scope=meta["markets"]["SA"]
    checked(root/"SA.parquet",scope["sha256"])
    days=scope["days"]
    results={}
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_parquet(str(root/"SA.parquet")).create_view("tape")
        tape={}
        for key,i,px in db.sql("select id,i,px from tape").fetchall():
            require((key,i) not in tape and px is not None, "Missing or duplicate strict quote")
            tape[key,i]=px
        for year,path in [*zip(range(2019-len(earlier),2019),earlier),(2019,first),(2020,second)]:
            universe=db.execute("""select distinct id,code,isin from gold
                where market='SA' and currency='BRL' and year(fill)=? and length(isin)=12""",[year]).fetchall()
            ids={(code,isin):key for key,code,isin in universe}
            require(len(ids)==len(universe)==len(set(ids.values())), "Ambiguous listing")
            prices=read(path,year,ids)
            rows=db.execute("""with periods as (select distinct id,k from gold where market='SA'
                and currency='BRL' and length(isin)=12 and year(fill)=? and cash_flag='' and isin_lines=1)
                select id,k from periods order by id,k""",[year]).fetchall()
            checks={}
            for key,k in rows:
                require(key in ids.values() and 0<=k<len(days) and int(days[k][:4])==year,"Missing dated identity")
                i=k
                while i<len(days) and days[i][:7]==days[k][:7]:
                    require((key,i) not in checks,"Duplicate observation")
                    checks[key,i]=classify(prices.get((key,days[i])),tape.get((key,i)))
                    i+=1
            results[year]=dict(sha256=DIGESTS[year],source=
                f"https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{year}.ZIP",
                listings=len(ids),observations=len(checks),quotes=len(prices),checks=dict(Counter(checks.values())),
                exceptions=[[k,days[i],v,prices.get((k,days[i])),tape.get((k,i))]
                            for (k,i),v in checks.items() if v!="same close"])
            print(year,len(prices),Counter(checks.values()))
    with out.open("x") as stream:
        json.dump(dict(release=PARENT,scope="BRL eligible fill months",years=results,promotions=0),stream,allow_nan=False)


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
