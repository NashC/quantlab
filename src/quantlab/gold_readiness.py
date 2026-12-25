"""Offline dashboard of scoped readiness and unresolved evidence."""
from pathlib import Path
import csv
import json
import sys
from collections import Counter


def read(folder,name):
    with (folder/name).open() as f:
        return list(csv.DictReader(f))


def render(folder):
    rows=read(folder,"trials.csv")
    if len({r["snapshot"] for r in rows})!=1:
        raise ValueError("Mixed or missing readiness snapshots")
    exits=Counter(r["result"] for r in read(folder,"exits.csv"))
    cash=Counter()
    for row in read(folder,"cash_review.csv"):
        cash[row["finding"]]+=int(row["months"])
    data=json.dumps(dict(rows=rows,exits=exits,cash=cash)).replace("<",r"\u003c")
    template=Path(__file__).with_name("gold_readiness.html").read_text()
    (folder/"Readiness.html").write_text(template.replace("__REPORT__",data))


if __name__=="__main__":
    render(Path(sys.argv[1]))
