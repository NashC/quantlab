"""Dated US ETF screen. No forward price joins in the selection query."""
from collections import defaultdict
from hashlib import sha256
import json

from quantlab.gold_quarter_lab import RULES, require, select, schedule


def screen(db, days):
    months, end = schedule(days, dict(start=2011,end=2020,frequency="monthly"))
    sql = """select id,code,k,signal,fill,momentum_63,momentum_126,momentum_252,
                    volatility_63,cash_flag,isin_lines,isin
             from g where market='US' and currency='USD' and asset_class='ETF'
             and k in (select unnest(?)) order by k,id"""
    rows = db.execute(sql,[months])
    fields = [col[0] for col in rows.description]
    groups = defaultdict(list)
    for values in rows.fetchall():
        row = dict(zip(fields,values,strict=True))
        k = row["k"]
        require(str(row["signal"]) == days[k-1] and str(row["fill"]) == days[k])
        groups[k].append(row)
    eligible, timeline, book = {}, [], {}
    for k in months:
        candidates = groups[k]
        require(len(candidates) == len({r["id"] for r in candidates}))
        clean = [r for r in candidates if r["cash_flag"] == ""]
        valid = [r for r in clean if r["isin_lines"] == 1 and r["isin"] and r["isin"].strip()]
        require(len(valid) == len({r["isin"] for r in valid}))
        require(all(r["code"] and r["code"].strip() for r in valid))
        require(len(valid) == len({r["code"] for r in valid}))
        eligible[k] = {r["id"] for r in valid}
        timeline.append([days[k],len(candidates),len(candidates)-len(clean),
                         len(clean)-len(valid),len(valid)])
        if days[k][5:7] in ("01","04","07","10"):
            book[k] = {rule:select(valid,rule) for rule in RULES if rule!="equal"}
    # Retrospective continuity diagnostics never enter book.
    spans = []
    for year in (2011,2016,2018,2020):
        starts = [k for k in months if days[k][:4] >= str(year)]
        common = set.intersection(*(eligible[k] for k in starts))
        complete = db.execute("""select id from t where i between ? and ?
          and id in (select unnest(?)) and isfinite(px) and px>0 and isfinite(ret) and ret> -1
          group by id having count(*)=count(distinct i) and count(*)=?""",
          [starts[0],end,sorted(common),end-starts[0]+1]).fetchall()
        spans.append([year,len(common),len(complete)])
    return book, dict(months=timeline,spans=spans,distinct=len(set.union(*eligible.values())))


def fingerprint(data):
    return sha256(json.dumps([data["snapshot"],"us-etf-v1",data["quarters"],data["funds"]],
                           sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()
