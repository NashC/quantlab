"""Prepare and process private batches of dated external source captures."""
import json
from datetime import date
from hashlib import sha256
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from quantlab.gold_event_expansion import settlement_signal
from quantlab.gold_event_review import require
from quantlab.gold_event_readiness import event_key


def queue(report):
    jobs={}
    for request in report["dividends"]["remaining"]:
        key,code,day=event_key(*request)
        if not re.fullmatch("[A-Z]{1,6}",code):
            jobs.setdefault("manual:"+code,[]).append([key,code,day])
        else:
            url=f"https://www.slickcharts.com/symbol/{code}/dividend"
            jobs.setdefault(url,[]).append([key,code,day])
    for row in report["claims"]:
        url=row["url"]
        require(urlsplit(url).scheme=="https")
        jobs.setdefault(url,[]).append(list(event_key(row["id"],row["code"],row["day"])))
    return jobs


def table(text):
    """Parse text tables with a dated cash column. Reject conflicting duplicate dates."""
    require(bool(re.search(r"Dividend\s*\|\s*Ex Div Date\s*\|\s*Pay Date",text)))
    records={}
    text=re.split(r"Dividend\s*\|\s*Ex Div Date\s*\|\s*Pay Date",text,maxsplit=1)[1]
    for value,day,paid in re.findall(r"\$([0-9]+(?:\.[0-9]+)?)\s*\|\s*(\d{4}-\d\d-\d\d)\s*\|\s*(\d{4}-\d\d-\d\d)",text):
        if day>"2020-12-31" or paid>"2020-12-31":
            continue
        require(date.fromisoformat(day)<=date.fromisoformat(paid))
        require(day not in records or records[day]==(value,paid))
        records[day]=(value,paid)
    return records


def intake(report,folder):
    jobs=queue(report)
    results=[]
    for url,keys in sorted(jobs.items()):
        name=sha256(url.encode()).hexdigest()+".txt"
        path=folder/name
        record=dict(url=url,file=name,requests=keys,status="pending")
        results.append(record)
        if url.startswith("manual:"):
            record["status"]="manual symbol mapping"
            continue
        if not path.is_file():
            continue
        require(not path.is_symlink() and 0<path.stat().st_size<=10000000)
        raw=path.read_bytes()
        header,body=raw.decode().split("\n",1)
        require(header.strip()==url)
        record.update(digest=sha256(raw).hexdigest(),status="review")
        if urlsplit(url).hostname=="www.slickcharts.com":
            data=table(body)
            identities={key for key,_,_ in keys}
            if len(identities)!=1:
                record["status"]="ambiguous symbol"
                continue
            record["matches"]=[[key,code,day,*data[day],url] for key,code,day in keys if day in data]
        else:
            signals={settlement_signal(line) for line in body.splitlines()}
            record["signals"]=sorted(signals-{"no signal"})
    return results


if __name__=="__main__":
    report,folder,destination=map(Path,sys.argv[1:])
    data=intake(json.loads(report.read_bytes()),folder)
    with destination.open("x") as f:
        json.dump(data,f,indent=2)
    print(len(data),"source jobs")
