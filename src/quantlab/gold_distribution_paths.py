"""Frozen monthly coverage sensitivities only. No execution or settlement rights."""
import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.historian import require

INVENTORY = "9685fad1a1f89ad44afa35d2419d9140a1431af76063f821634b14175914d0f7"
RAW = "85de149bb0ee952a5d174db7369ea2d1044d9ab1b004d43fa67124de7e5b640e"
CASH = "1791367c23fe06a9846c16c5d7d6a4276ba9956ccd7e9967ba0e6877d08b0c91"
GAPS = "06f1b3409c6c99603b2ae4c6f9619257a64a6d53d272684910a4eba48ea8bc9e"


def classify(raw, unit, amount, saved, route):
    if raw is None:
        return "missing receipt"
    currency, value = raw
    actual, expected = Decimal(value), Decimal(amount)
    if (not unit or currency != unit or not actual.is_finite() or not expected.is_finite()
            or min(actual, expected) <= 0 or abs(actual-expected) > Decimal("1e-12")):
        return "receipt conflict"
    if route not in ("matched", "needs evidence"):
        return "issuer review"
    if not saved:
        return "missing sensitivity"
    return "issuer" if route == "matched" else "archive"


def level(statuses):
    statuses = set(statuses)
    if not statuses or statuses - {"issuer", "archive"}:
        return "blocked"
    return "archive" if "archive" in statuses else "issuer"


def exit_screen(batch, meta):
    checked(batch/"exits.csv", "ea00c52e7cb282c80cb655bb5ddc4762ba310c80c08280257190a47c9b6f709a")
    counts = Counter()
    days = meta["markets"]["US"]["days"]
    with (batch/"exits.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["route"] != "estimate only - needs settlement":
                counts["unresolved"] += 1
                continue
            terms = meta["estimates"][row["id"]]
            next_session = days[days.index(row["last"]) + 1]
            counts["scenario_only" if terms["effective"] <= next_session else "late"] += 1
    return dict(counts)


def build(root, batch, folder, tape, out):
    checked(root/"execution.json", PARENT)
    checked(batch/"cash.csv", CASH)
    checked(tape, TAPE)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(folder/"receipts.parquet", INVENTORY)
    checked(root/"gold.parquet", meta["signals"])
    files = sorted(folder.glob("cash-*.parquet"))
    require(len(files)==17 and sha256(b"".join(f.read_bytes() for f in files)).hexdigest()==RAW,
            "Cash archive changed")
    paths = defaultdict(list)
    totals = Counter()
    h = sha256()
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("signals")
        eligible, unique = db.sql("""select count(*), count(distinct (market,id,k))
            from signals where cash_flag='' and isin_lines=1 and length(isin)=12""").fetchone()
        require(eligible == unique == 395077, "Unexpected eligible universe")
        db.read_parquet(str(folder/"receipts.parquet")).create_view("inventory")
        db.read_csv(str(batch/"cash.csv"), header=True, all_varchar=True).create_view("events")
        db.read_parquet([str(f) for f in files]).create_view("receipts")
        db.read_parquet(str(tape)).create_view("saved")
        require(not db.sql("""select 1 from events e left join inventory a
            on a.receipt=e.receipt::bigint
            where (a.receipt is not null and (a.kind is distinct from 'div'
               or a.market is distinct from e.market or a.code is distinct from e.code))
               or (a.receipt is null and exists
                  (select 1 from receipts r where r.receipt=e.receipt::bigint))
            limit 1""").fetchone(), "Dividend receipt identity mismatch")
        events = {}
        used = set()
        for market,key,day,unit,amount,route,denom,value,i in db.sql("""
            select e.market,e.id,e.ex_date,e.currency,e.amount,e.route,r.denom,r.value_text,s.i
            from events e left join receipts r on r.receipt=e.receipt::bigint
             and r.ex_date::date=e.ex_date::date
            left join saved s on s.market=e.market and s.id=e.id::bigint
             and s.receipt=e.receipt::bigint and s.ex_date::date=e.ex_date::date
             and abs(s.amount-e.amount::double)<=1e-12
             and s.px>0 and s.prior_px>0 and isfinite(s.px*s.prior_px)
             and abs(s.ret-((s.px+s.amount)/s.prior_px-1))<1e-10""").fetchall():
            event = market,int(key),day
            require(event not in events, "Ambiguous distribution")
            if i is not None:
                require(meta["markets"][market]["days"][i]==day, "Session drift")
            raw = None if value is None else (denom,value)
            events[event] = classify(raw,unit,amount,i is not None,route)
        for f in sorted(batch.glob("*-gaps.parquet")):
            market = f.name.split("-")[0]
            days = meta["markets"][market]["days"]
            gaps = db.read_parquet(str(f)).project("id,k,i,role").order("id,k,i,role").fetchall()
            h.update(f.name.encode()+str(gaps).encode())
            for key,k,i,role in gaps:
                event = (market,key,days[i])
                status = events.get(event) if role=="holding" else None
                if status:
                    require(event not in used, "Repeated dividend gap")
                    used.add(event)
                    totals[status] += 1
                paths[market,key,days[k]].append(status or "other")
    require(h.hexdigest()==GAPS and used==events.keys() and len(events)==6334, "Gap mismatch")
    results = {k:level(v) for k,v in paths.items() if "other" not in v}
    require(len(results)==6250 and len(paths)==12667, "Monthly denominator changed")
    strict = eligible - len(paths)
    counts = Counter(results.values())
    summary = dict(release=PARENT, exit_screen=exit_screen(batch,meta), events=dict(totals), cash_only=dict(counts),
                   strict=strict, eligible=eligible, promotions=0,
                   issuer_sensitivity=strict+counts["issuer"],
                   archive_including_issuer=strict+counts["issuer"]+counts["archive"])
    out.mkdir(mode=0o700)
    for name, header, data in [("events","market id ex_date status",events),
                               ("paths","market id fill level",results)]:
        with (out/f"{name}.csv").open("x", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header.split())
            writer.writerows((*k,v) for k,v in sorted(data.items()))
    (out/"summary.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    build(*map(Path,sys.argv[1:]))
