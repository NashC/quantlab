"""Diagnostic queues only. Never replace a price, remove a day or credit proceeds."""
import csv
import json
import sys
from math import isfinite
from collections import Counter
from decimal import Decimal
from pathlib import Path

from quantlab.gold_dividend_verify import compare, evidence
from quantlab.gold_exchange_days import confirmed
from quantlab.gold_holding_batch import reconcile
from quantlab.gold_lab import checked
from quantlab.gold_monthly_coverage import inventory
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require

REGISTRY = "c7b3bb05030c20b4467c5f043c799f862b8740b4c8f5ebcae1c3bff504e31148"


def exit_route(market, asset, currency, code, last, price, terms):
    if (market, asset, currency) != ("US", "Common Stock", "USD") or not terms:
        return "needs terms"
    if (not price or not isfinite(price) or price <= 0 or not isfinite(terms["cash"])
            or terms["code"] != code or terms["last"] != last or terms["price"] != price
            or not last <= terms["effective"] <= "2020-12-31" or not terms["cash"] > 0):
        return "terms conflict"
    return "estimate only - needs settlement"


def calendar_route(closed, traded, strict):
    if closed:
        return "closure conflict" if traded or strict else "closure review"
    return "peer activity" if strict else "calendar review"


def queues(db, m, scope, estimates, records, rows):
    db.execute("""create or replace temp table held as
        select id,k,i,day,cause from gaps join evidence using(id,i) where role='holding'""")
    cash = db.execute("""select h.id,g.code,g.isin,g.currency,h.day,c.amount,c.receipt,g.fill
        from held h join consistent c using(id,i) join gold g using(id,k)
        where market=? and cause='cash arithmetic matched' order by h.id,h.day""", [m]).fetchall()
    for key, code, isin, unit, day, amount, receipt, fill in cash:
        status, matches = compare(records.get((m,code,isin,unit), []), key, day, Decimal(str(amount)))
        rows["cash"].append([m,key,code,isin,unit,fill,day,amount,receipt,status,
                             " ".join(sorted({r[3] for r in matches}))])

    dates = db.sql("""with missing as
        (select h.i,h.day,count(*) n,count(*) filter(where s.cause='status 3') successor
         from held h left join held s on s.id=h.id and s.k=h.k and s.i=h.i+1
         where h.cause='absent' group by h.i,h.day),
        activity as (select i,count(distinct id) traded from raw semi join missing using(i)
         where volume>0 and px>0 and isfinite(volume*px) and not recovered group by i),
        marks as (select i,count(distinct id) strict_count from strict_marks group by i)
        select day,n,successor,coalesce(traded,0),coalesce(strict_count,0)
        from missing left join activity using(i) left join marks using(i) order by day""")
    for day, n, successor, traded, strict in dates.fetchall():
        rows["sessions"].append([m,day,n,successor,traded,strict,
                                 calendar_route(confirmed(m,day),traded,strict)])

    ends = db.execute("""select p.id,g.code,g.isin,g.population,g.asset_class,g.currency,p.fill,
        p.last_i,t.px from paths p join gold g using(id,k)
        left join strict_marks t on t.id=p.id and t.i=p.last_i
        where g.market=? and p.result='ended' order by p.id,p.k""", [m]).fetchall()
    for key, code, isin, pop, asset, unit, fill, i, px in ends:
        last = scope["days"][i]
        terms = estimates.get(str(key)) if m == "US" else None
        route = exit_route(m,asset,unit,code,last,px,terms)
        rows["exits"].append([m,key,code,isin,pop,asset,unit,fill,last,px,route])

    return db.sql("""with classified as
        (select g.id,g.k,g.role,e.cause,
         lag(g.i) over w as prev_i, lag(e.cause) over w as prev_cause,g.i
         from gaps g join evidence e using(id,i) window w as (partition by g.id,g.k order by g.i))
        select count(*) from (select id,k from classified group by id,k
        having bool_or(cause='absent') and bool_and(role='holding' and (cause='absent'
        or (cause='status 3' and prev_i=i-1 and prev_cause='absent')) is true))""").fetchone()[0]


def build(root, history, registry, checks, out):
    checked(registry, REGISTRY)
    records = evidence(registry, checks)
    checked(root/"execution.json", PARENT)
    estimates = json.loads((root/"execution.json").read_bytes())["estimates"]
    fields = dict(cash="market id code isin currency fill ex_date amount receipt route sources",
                  sessions="market day absent adjacent_status3 traded strict route",
                  exits="market id code isin population asset currency fill last close route")
    rows = {k:[] for k in fields}
    bounds = {}
    def collect(db, m, scope):
        bounds[m] = queues(db, m, scope, estimates, records, rows)

    inventory(root, out)
    reconcile(root, history, out, collect=collect)
    report = json.loads((out/"reconciliation.json").read_bytes())
    held = report["monthly_held"]
    checked(registry, REGISTRY)
    coverage = json.loads((out/"coverage.json").read_bytes())["markets"]
    for market, totals in coverage.items():
        expected = report["markets"][market]["monthly_held"]
        require(sum(r[0] == market for r in rows["cash"]) == expected.get("cash arithmetic matched", 0)
                and sum(r[2] for r in rows["sessions"] if r[0] == market) == expected.get("absent", 0),
                "Market totals disagree")
        actual = sum(r[0] == market for r in rows["exits"])
        require(actual == totals["primary"].get("ended", 0), "Exit count mismatch")
    for queue, positions in (("cash",(0,1,6)), ("exits",(0,1,7)), ("sessions",(0,1))):
        keys = {tuple(r[i] for i in positions) for r in rows[queue]}
        require(len(keys) == len(rows[queue]), "Duplicate market event")
    require(len(rows["cash"]) == held["cash arithmetic matched"] and
            sum(r[2] for r in rows["sessions"]) == held["absent"], "Unreconciled queues")
    summary = dict(release=PARENT, registry=REGISTRY, promotions=0, proceeds_credited=0,
                   absence_chain_upper_bound=sum(bounds.values()), by_market=bounds)
    for key, data in rows.items():
        header = fields[key].split()
        summary[key] = dict(Counter(r[header.index("route")] for r in data))
        with (out/f"{key}.csv").open("x",newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(data)
    (out/"summary.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
