"""Diagnose first blockers on corrected calendars. Keep trial assumptions frozen."""
from collections import Counter
import csv
from functools import partial
import json
from pathlib import Path
import sys

import duckdb

from quantlab.gold_calendar_trials import simulate
from quantlab.gold_lab import checked
from quantlab.gold_market_rebuild import build
from quantlab.gold_reviewed import TAPE

# Approval, amount, record and payment dates. Independent ex-date corroboration.
RRHI = ("https://www.robinsonsretailholdings.com.ph/wp-content/uploads/2022/01/"
        "PSE-Disclosure-Form-6-1-Declaration-of-cash-dividend-on-June-9-2016-2.pdf#page=2",
        "https://ph.investing.com/equities/robinsons-reta-dividends")


def classify(status, amount, prior, reviewed):
    if reviewed:
        return "issuer corroborated"
    if amount and prior and amount > .05*prior:
        return "large distribution review"
    if status == 10 and amount:
        return "cash scenario"
    return {None: "absent", 2: "no trade", 3: "sequence break", 10: "cash mismatch",
            12: "adjustment review", 13: "extreme change"}.get(status, f"bar status {status}")


def investigate(market, listings, base, days, data, before, after, root, out, *, review):
    directory = {int(r["id"]): r for r in listings}
    keys = sorted({k for _, k in after})
    revised = {day:i for i, day in enumerate(days)}
    with duckdb.connect(config={"threads":1}) as db:
        db.read_parquet(str(root/"bars-*.parquet"), union_by_name=True).create_view("bars")
        rows = db.execute("select id,i,status from bars where id in (select unnest(?))",[keys]).fetchall()
        status = {(k, base[i]): s for k,i,s in rows}
        strict = {key for key, s in status.items() if s == 9}
        db.read_parquet(str(review/"sensitivity.parquet")).create_view("cash")
        cash = db.execute("""select id,ex_date::date,amount,px,prior_px,ret,vendor_return
                             from cash where market=?""",[market]).fetchall()
    def trials(series):
        return list(simulate(days, series, after, directory, strict, diagnostics=True))
    reference = trials(data[1])
    reviewed, scenario = {}, {}
    amounts = {}
    for k, date, amount, px, prior, ret, vendor in cash:
        d = str(date)
        i = revised.get(d)
        if k not in data[1] or not i or status.get((k,d)) != 10:
            continue
        prices, returns = data[1][k]
        if (not 0 < amount < prior or prices.get(i) != px or prices.get(i-1) != prior or i-1 not in returns
                or (k,days[i-1]) not in strict or i in returns
                or not abs((px+amount)/prior-1-ret) < 1e-10
                or not abs(px/(prior-amount)-1-vendor) <= .0001):
            continue
        amounts[k,d] = (amount, prior)
        if not 0 < amount <= .05*prior or abs(ret-vendor) > .0005:
            continue
        scenario[k,i] = ret
        if ((market,k,d,amount) == ("PSE",564139,"2016-06-24",.63)
                and directory[k]["code"] == "RRHI" and directory[k]["isin"] == "PHY7318T1017" and directory[k]["currency"] == "PHP"):
            reviewed[k,i] = ret
    def rerun(additions):
        series = data[1].copy()
        for k,i in additions:
            if series[k] is data[1][k]:
                prices, returns = data[1][k]
                series[k] = prices, returns.copy()
            series[k][1][i] = additions[k,i]
        return trials(series)
    evidence, exploratory = rerun(reviewed), rerun(scenario)
    diagnostics, packets = [], []
    for row, verified, trial in zip(reference, evidence, exploratory, strict=True):
        for field in ("year", "asset", "frequency", "rule"):
            if not row[field] == verified[field] == trial[field]:
                raise ValueError("Mismatched trial")
        if row["status"] != "mark":
            continue
        if verified["status"] == "complete":
            used = verified["legs"][0]["used_marks"]
            if [(k, days[i]) for k, _, i in used if (k, i) in reviewed] != [(564139, "2016-06-24")]:
                raise ValueError("Missing RRHI evidence on recovered path")
            verified["supplemental_marks"] = verified.pop("calendar_marks")
            verified.update(market=market, sources=RRHI, currency="PHP", amount=.63,
                            ex_date="2016-06-24", code="RRHI", isin="PHY7318T1017")
            packets.append(verified)
        b = row["blocker"]
        k, day = b["id"], b["day"]
        amount, prior = amounts.get((k,day),(None,None))
        label = classify(status.get((k,day)), amount, prior, (k,revised[day]) in reviewed)
        if label == "cash scenario" and (k, revised[day]) not in scenario:
            label = "convention review"
        diagnostics.append([market, row["year"], row["frequency"], row["asset"], row["rule"],
                            k,b["code"],day,label,amount,verified["status"],verified.get("reason",""),
                            trial["status"],trial.get("reason","")])
    (out/f"{market}-recovered.json").write_text(json.dumps(packets, allow_nan=False, sort_keys=True))
    with (out/f"{market}-failures.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow("market year frequency asset rule id code day classification amount evidence next_evidence scenario next_scenario".split())
        w.writerows(diagnostics)
    print(market,Counter(r[8] for r in diagnostics),Counter((r[10],r[12]) for r in diagnostics))


if __name__ == "__main__":
    history, package, folder, review, out = map(Path,sys.argv[1:])
    checked(review/"sensitivity.parquet", TAPE)
    build(history, package, folder, out, replay=partial(investigate, review=review))
