"""Compare private event references and rerun unmodified discovery controls."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

from quantlab.gold_event_review import require
from quantlab.gold_lab import checked
from quantlab.gold_member_screen import plans, screen

BATCH="033f2c8b9762861c27c5aeaed3ed911495ea268ba36c3c87cdf577e56530021a"
REFERENCES="3a80cac7618191c004d37147ef5a4697f228953311745161ee34cf224153eea1"


def compare_amount(archive,reference):
    amount=Decimal(str(archive))
    displayed=Decimal(reference)
    require(amount.is_finite() and displayed.is_finite() and amount>0 and displayed>0)
    if amount==displayed:
        return "exact amount"
    if amount.quantize(displayed,rounding=ROUND_HALF_UP)==displayed:
        return "precision review"
    return "amount conflict"


def event_key(key,code,day):
    require(type(key) is int and key>0 and isinstance(code,str) and bool(code))
    require(date.fromisoformat(day).isoformat()==day and "2011-01-01"<=day<="2020-12-31")
    return key,code,day


def lookup(row):
    return event_key(row["id"],row["code"],row["day"])


def match_cash(rows,refs):
    index={}
    for key,code,day,value,payment,url in refs:
        k=event_key(key,code,day)
        require(date.fromisoformat(payment).isoformat()==payment and k not in index and day<=payment<="2020-12-31" and
                url==f"https://www.slickcharts.com/symbol/{code}/dividend")
        index[k]=(value,payment,url)
    result=[]
    for row in rows:
        if row["result"]!="internal agreement":
            continue
        key=lookup(row)
        ref=index.pop(key,None)
        if not ref:
            result.append(dict(row,check="needs independent source"))
            continue
        value,payment,url=ref
        check=compare_amount(row["amount"],value)
        result.append(dict(row,check=check,external_amount=value,payment=payment,source=url))
    require(not index)
    return result


def match_splits(rows,refs):
    factors={event_key(key,code,day):(n,d,url) for key,code,day,n,d,url in refs}
    require(len(factors)==len(refs))
    result=[]
    for row in rows:
        if "split_factor" not in row:
            continue
        ref=factors.pop(lookup(row),None)
        if not ref:
            result.append(dict(row,check="ratio unconfirmed"))
            continue
        n,d,url=ref
        require(type(n) is int and type(d) is int and n>0 and d>0 and url.startswith("https://www.sec.gov/"))
        ratio=n/d
        # A confirmed ratio alone does not determine the units of archived bars.
        label="ratio only" if abs(ratio-row["split_factor"])<1e-12 else "factor conflict"
        result.append(dict(row,check=label,reference_ratio=ratio,source=url))
    require(not factors)
    return result


def match_exits(rows,refs):
    amounts={event_key(key,code,day):(amount,url) for key,code,day,amount,url in refs}
    require(len(amounts)==len(refs))
    result=[]
    for row in rows:
        if row["result"]!="cash terms candidate":
            continue
        require(lookup(row) in amounts)
        value,url=amounts.pop(lookup(row))
        require(url.startswith("https://") and row["settlement"] is None and row["available_cash"]==0)
        label="amount only" if Decimal(value)==Decimal(row["gross_per_share"]) else "amount conflict"
        result.append(dict(row,check=label,reference_amount=value,reference_url=url))
    require(not amounts)
    return result


def run(package,review,calendar,folder):
    checked(folder/"batch.json",BATCH)
    checked(folder/"references.json",REFERENCES)
    data=json.loads((folder/"batch.json").read_bytes())
    refs=json.loads((folder/"references.json").read_bytes())
    studio=SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar)
    with ThreadPoolExecutor(max_workers=4) as workers:
        replay=workers.submit(screen,studio)
        tasks={k:workers.submit(fn,data[k],refs[k]) for k,fn in
               (("dividends",match_cash),("basis",match_splits),("exits",match_exits))}
        results={k:f.result() for k,f in tasks.items()}
        strict=replay.result()
    require([x["plan"] for x in strict["rows"]]==list(plans()))
    require(all(len(x["blockers"])==2 and all(b is None or isinstance(b,str) and b
                for b in x["blockers"]) for x in strict["rows"]))
    summary={k:dict(Counter(x["check"] for x in v)) for k,v in results.items()}
    summary["strict_complete"]=sum(not any(x["blockers"]) for x in strict["rows"])
    summary["strict_attempts"]=len(strict["rows"])
    report=dict(batch=BATCH,references=REFERENCES,summary=summary,strict=strict,
                execution_authorized=False,**results)
    with NamedTemporaryFile("w",dir=folder,delete=False) as f:
        f.write(json.dumps(report,allow_nan=False,sort_keys=True))
    Path(f.name).replace(folder/"readiness.json")
    print(summary)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
