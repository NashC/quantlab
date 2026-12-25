"""Compare frozen price blockers with independent sources, without changing the tape."""
import argparse
import csv
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
import json
import re
from pathlib import Path
import time
import subprocess
from zipfile import BadZipFile
from zipfile import ZipFile

from quantlab.gold_documents import cached, checked_queue, PRICES
from quantlab.gold_reviewed import PARENT

B3 = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A2019.ZIP"
PILOT = {"091180","091230","114800","130680","006390","007630"}


class InvalidRange(ValueError):
    """A reported trade is outside its daily high and low."""


def korea(data):
    rows = {}
    text = data.decode("utf-8").strip()
    header = "['날짜', '시가', '고가', '저가', '종가', '거래량', '외국인소진율']"
    if text.count(header)!=1:
        raise ValueError("Unexpected quote fields")
    records=json.loads(text.replace(header,"[]"))
    if not isinstance(records,list) or not records or records[0]!=[]:
        raise ValueError("Malformed quote response")
    for fields in records[1:]:
        day,op,high,low,close,vol,_ = fields
        d = date.fromisoformat(day)
        if (d in rows or any(type(n)!=int or n<0 for n in (op,high,low,close,vol))):
            raise ValueError("Invalid or duplicate quote")
        if vol and not 0<low<=min(op,close)<=max(op,close)<=high:
            raise InvalidRange(day)
        rows[d]=(close,vol)
    return rows


def brazil(data):
    rows = {}
    with ZipFile(BytesIO(data)) as z:
        if z.namelist()!=["COTAHIST_A2019.TXT"] or z.infolist()[0].file_size>600000000:
            raise ValueError("Unexpected exchange archive")
        with z.open(z.namelist()[0]) as f:
            for line in f:
                if (line[:2]!=b"01" or line[12:24].strip()!=b"BSEV3" or line[24:27]!=b"010"
                        or line[230:242]!=b"BRBSEVACNOR3"):
                    continue
                d=date.fromisoformat(line[2:10].decode())
                if len(line.rstrip(b"\r\n"))!=245 or d.year!=2019 or d in rows or int(line[210:217])!=1:
                    raise ValueError("Ambiguous B3 quote")
                rows[d]=(int(line[108:121])/100,int(line[152:170]))
    return rows


def assess(row, quotes, days):
    day=date.fromisoformat(row["day"])
    i=days.index(row["day"])
    if not 0<i<len(days)-1:
        return "boundary"
    if day not in quotes:
        return "no source row"
    px,vol=quotes[day]
    if not vol:
        return "no source volume"
    if px<=0 or row["close"] and px!=float(row["close"]):
        return "close differs"
    for offset,key in [(-1,"prior"),(1,"next")]:
        neighbor=quotes.get(date.fromisoformat(days[i+offset]))
        if not row[key] or not neighbor or not neighbor[1] or neighbor[0]!=float(row[key]):
            return "neighbor review"
    return "candidate only"


def compare(folder,package,fetch=False,expand=False):
    raw=(package/"execution.json").read_bytes()
    if sha256(raw).hexdigest()!=PARENT:
        raise ValueError("Unexpected calendar release")
    meta=json.loads(raw)
    price_rows=checked_queue(folder/"price_review.csv",PRICES)
    output = "expanded_checks.csv" if expand else "source_checks.csv"
    with (folder/output).open("w") as f:
        writer=csv.writer(f)
        writer.writerow("market id code day hits archive_issue check close volume sha256 source".split())
        for r in price_rows:
            market,code=r["market"],r["code"]
            d=date.fromisoformat(r["day"])
            if d>date(2020,12,31):
                raise ValueError("Outside discovery")
            if (market=="KO" and code in PILOT) or (expand and market in {"KO","KQ"} and re.fullmatch(r"[0-9]{6}",code)):
                lo,hi=d-timedelta(days=8),min(date(2020,12,31),d+timedelta(days=8))
                url=(f"https://api.finance.naver.com/siseJson.naver?symbol={code}&requestType=1"
                     f"&startTime={lo:%Y%m%d}&endTime={hi:%Y%m%d}&timeframe=day")
                path,reader,limit=folder/f"{code}-{d}.txt",korea,40000
            elif (market,code,d.year)==("SA","BSEV3",2019):
                path,reader,limit,url=folder/"B3.zip",brazil,45000000,B3
            else:
                continue
            if fetch and not path.exists():
                time.sleep(1)
            digest=""
            try:
                data=cached(path,url,fetch,limit)
                digest=sha256(data).hexdigest()
                quotes=reader(data)
                if reader is korea and any(not lo<=day<=hi for day in quotes):
                    raise ValueError("Quote outside requested window")
                status=assess(r,quotes,meta["markets"][market]["days"])
            except InvalidRange:
                status,quotes="invalid OHLC",{}
            except subprocess.SubprocessError:
                fetch=False
                status,quotes="fetch stopped",{}
            except (ValueError,TypeError,OSError,BadZipFile):
                status,quotes="source unavailable or invalid",{}
            writer.writerow([market,r["id"],code,d,r["hits"],r["reason"],status,
                             *quotes.get(d,("","")),digest,url])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("package",type=Path)
    parser.add_argument("--fetch",action="store_true")
    parser.add_argument("--expand-korea",action="store_true")
    args=parser.parse_args()
    compare(args.folder,args.package,args.fetch,args.expand_korea)
