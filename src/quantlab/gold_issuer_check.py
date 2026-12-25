"""Check independent ex-date totals, preserving all Silver grades."""
import csv
from decimal import Decimal
import json
from pathlib import Path
import sys

import duckdb
from quantlab.history_workbooks import _ishares
from quantlab.gold_lab import checked
from quantlab.history_sources import state_street_cash

# Frozen iShares files have fund-specific ticker evidence. Require the same share class.
ISIN = dict(EFA="US4642874659", EEM="US4642872349", IWM="US4642876555",
            IEF="US4642874402", TLT="US4642874329")


def compare(directory, queue, out, package, history):
    out.mkdir(mode=0o700,exist_ok=True)
    funds=json.loads((directory/"evidence.json").read_text())["funds"]
    with queue.open() as f:
        rows=[r for r in csv.DictReader(f) if r["asset_class"]=="ETF"]
    checked(package/"gold.parquet",json.loads((package/"execution.json").read_text())["signals"])
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        db.read_parquet(str(history/"breadth-v14/actions.parquet")).create_view("actions")
        keys={(int(r["id"]),r["session"]) for r in rows}
        for key,code,isin,date,amount in db.sql("""select distinct id,code,isin,ex_date,amount
                from gold join actions using(id) where market='US' and asset_class='ETF'
                and ex_date<='2020-12-31' and kind='cash' and events=1 and not wrong_unit
                order by id,ex_date""").fetchall():
            day=str(date)[:10]
            if (key,day) not in keys:
                rows.append(dict(id=key,code=code,isin=isin or "",session=day,amount=str(amount),months=""))
    book=directory/"distributions.xlsx"
    checked(book,funds["SPY"]["dividends"]["sha256"])
    ids={}
    totals=state_street_cash(book.read_bytes(),symbols={r["code"] for r in rows},
                             cusips=ids,components={})
    for code in ISIN:
        item=funds[code]["dividends"]
        checked(directory/(code+".xls"),item["sha256"])
        records=_ishares((directory/(code+".xls")).read_bytes(),code,
                         dict(item,through="2020-12-31"),funds[code].get("splits",{}).get("rows",[]))
        totals[code]={day:Decimal(v.numerator)/v.denominator for day,v in records.items()}
    with (out/"issuer_checks.csv").open("w") as f:
        w=csv.writer(f)
        w.writerow("code isin id session archive_total issuer_total result months issuer".split())
        for row in rows:
            code,isin,day=row["code"],row["isin"],row["session"]
            amount=totals[code].get(day)
            if day>"2020-12-31" or not totals[code]:
                continue
            matched=amount is not None and (isin==ISIN[code] if code in ISIN else
                     len(isin)==12 and isin.startswith("US") and isin[2:-1]==ids[code][day])
            result="date review" if amount is None else "identity review" if not matched else (
                "amount matched" if abs(amount-Decimal(row["amount"]))<=Decimal("0.000005")
                else "amount differs")
            w.writerow([code,isin,row["id"],day,row["amount"],amount,result,row["months"],
                        "iShares" if code in ISIN else "State Street"])


if __name__=="__main__":
    compare(*map(Path,sys.argv[1:]))
