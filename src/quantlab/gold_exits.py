"""Cross-check historical all-cash evidence against eligible listing IDs and final quotes."""
import csv
import json
from pathlib import Path
import sys

import duckdb
from quantlab.gold_lab import checked, resolve


def inventory(root,out):
    out.mkdir(exist_ok=True,mode=0o700)
    meta=json.loads((root/"execution.json").read_text())
    us=meta["markets"]["US"]
    days=us["days"]
    checked(root/"US.parquet",us["sha256"])
    checked(root/"gold.parquet",meta["signals"])
    with duckdb.connect(config={"threads":2}) as db, (out/"exits.csv").open("w") as f:
        db.read_parquet(str(root/"US.parquet")).create_view("tape")
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        w=csv.writer(f)
        w.writerow("id code last_quote effective prior cash result source".split())
        quotes={str(i):(k,px) for i,k,px in db.sql("""select id,max(i),arg_max(px,i)
                 from tape group by id""").fetchall()}
        names=dict(db.sql("""select cast(id as varchar),min(code) from gold where market='US'
                    and asset_class='Common Stock' and currency='USD' group by id having count(distinct code)=1""").fetchall())
        for key,t in meta["estimates"].items():
            k,px=quotes.get(key,(-1,None))
            if key not in names:
                result="no Gold stock history"
            elif not 0<=k<len(days)-1 or us["last"].get(key)!=k:
                result="terminal mark unavailable"
            elif resolve(names[key],int(key),k+1,{k:(0,px)},days,k,meta["estimates"],True):
                result="scenario only"
            else:
                result="terms or date mismatch"
            w.writerow([key,t["code"],t["last"],t["effective"],px,t["cash"],result,t["source"]])


if __name__=="__main__":
    inventory(*map(Path,sys.argv[1:]))
