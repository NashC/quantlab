"""Render a private standalone dashboard from frozen quarterly runs."""
import json
from pathlib import Path
import sys

from quantlab.gold_quarter_lab import PARENT,BATCH,COST,RULES,POLICIES,require


def html(folder):
    data=json.loads((folder/"quarters.json").read_bytes())
    rows=data["runs"]
    require(data["snapshot"]==PARENT and data["batch"]==BATCH and data["fee_bp"]==COST
            and data["execution_authorized"] is False)
    dates={f"{y}-{m:02}" for y in range(2011,2021) for m in (1,4,7,10)}
    require(len(rows)==600 and {(x["rule"],x["policy"],x["start"][:7]) for x in rows}
            =={(m,p,d) for m in RULES for p in POLICIES for d in dates})
    require(all(("net" in x)!=("block" in x) and x["signal"]<x["start"]<x["end"]<="2020-12-31"
                for x in rows))
    payload=json.dumps(rows,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
    page=Path(__file__).with_name("gold_quarters.html").read_text().replace("/*RUNS*/",payload)
    return page


def render(folder):
    (folder/"Quarterly Lab.html").write_text(html(folder))


if __name__=="__main__":
    render(Path(sys.argv[1]))
