"""Reconcile dated gross cash evidence. Private research reports only."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

import duckdb

from quantlab.gold_calendar_screen import panel
from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_issuer_acquire import JOBS, identity
from quantlab.gold_reviewed import PARENT, TAPE

# Frozen action tables and reviewed candidate inputs, in that order.
INPUTS = {
    "US": ("8c6b0c3242331de47d081195bf78c2b13c1f918574db41451b075f8a61e2f49e",
           "ac219d10e5b8e2e2c04804495d800ffc6c98161367358c5d6b81069bf52ec9b2"),
    "TO": ("06a4656fd3ef382418c97e5a66998f29123cad6a777cb77074843e8abe7c457e",
           "159c09b1698be04a489deae3f877d239d71b5845351590045be2bd7438ae15df"),
    "XETRA": ("95f048cdd5555acf208ff4c78e11c59eede674c796f9a8fdb83aeac0e7145c7d",
              "daec7a27ceb8424a8b98433aba24371494ba195c8da05808f23850dcec0459f5"),
    "LSE": ("67da4ce3fd87fc6f18d0dd5d8a389e4ee7eb8016f68b4d378441733a6794788c",
            "b4e0285effdd5cc05503a9a16b315740929b83e7fc6c654204595a0fd1bd8017"),
}
ISSUER_CHECKS = "034a5fb46bdb882b8574af8bc71f0fa006e3fd66a75a7775fb65ec45a06670ab"
EPS = Decimal("0.000005")


# Only reviewed combinations can supply unscoped issuer records.
ISSUERS = {
    ("TO", "FTS", "CA3495531079", "CAD"): "www.fortisinc.com",
    ("TO", "TD", "CA8911605092", "CAD"): "www.td.com",
    ("LSE", "UANC", "GB00BKT04W07", "GBX"): "www.urbanandcivic.com",
    ("XETRA", "AIR", "NL0000235190", "EUR"): "www.airbus.com",
}


def validate_source(key, links):
    if any(key == identity(name) and url == links for name, (_,url) in JOBS.items()):
        return
    host = ISSUERS.get(key)
    if not host or not links.split():
        raise ValueError("Unreviewed issuer or share class")
    for link in links.split():
        url = urlsplit(link)
        if url.scheme != "https" or url.netloc != host or url.path in ("", "/"):
            raise ValueError("Source does not match issuer")


def evidence(registry, checks):
    records = defaultdict(list)
    with registry.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != "market code isin currency ex_date amount status source".split():
            raise ValueError("Unexpected issuer registry columns")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("Incomplete issuer record")
            day = date.fromisoformat(row["ex_date"])
            value = Decimal(row["amount"])
            if (row["market"] not in INPUTS or len(row["isin"]) != 12 or not row["code"]
                    or not row["currency"] or not value.is_finite() or value <= 0
                    or day.year > 2020 or row["status"] not in {"declared", "withdrawn"}
                    or not row["source"].startswith("https://")):
                raise ValueError("Invalid dividend evidence")
            key = tuple(row[f] for f in ("market", "code", "isin", "currency"))
            validate_source(key, row["source"])
            records[key].append((day, value, row["status"], row["source"], None))
    checked(checks, ISSUER_CHECKS)
    with checks.open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["result"] in {"amount matched", "amount differs"}:
                key = ("US", row["code"], row["isin"], "USD")
                records[key].append((date.fromisoformat(row["session"]), Decimal(row["issuer_total"]),
                                     "declared", row["issuer"]+" / issuer_checks.csv", int(row["id"])))
    return records


def compare(records, key, day, amount):
    local = [r for r in records if r[4] is None or r[4] == key]
    same = [r for r in local if r[0] == day]
    if not same:
        nearby = [r for r in local if abs((r[0]-day).days) <= 5]
        return ("date review", nearby) if nearby else ("needs evidence", [])
    if len({(r[1], r[2]) for r in same}) != 1:
        return "conflicting evidence", same
    if same[0][2] == "withdrawn":
        return "withdrawn", same
    return ("matched" if abs(same[0][1]-amount) <= EPS else "amount review"), same


def verify(market, history, package, review, candidates, out, records, scope):
    actions = panel(history, market)/"actions.parquet"
    source = candidates/f"{market}-candidates.csv"
    checked(actions, INPUTS[market][0])
    checked(source, INPUTS[market][1])
    checked(package/f"{market}.parquet", scope["sha256"])
    with duckdb.connect(config={"threads": 1, "memory_limit": "750MB"}) as db:
        db.read_csv(str(source), header=True, all_varchar=True).create_view("windows")
        db.read_parquet(str(actions)).create_view("actions")
        db.read_parquet(str(review/"sensitivity.parquet")).create_view("cash")
        db.read_parquet(str(package/f"{market}.parquet")).create_view("tape")
        rows = db.execute("""with grouped as (
            select id::bigint as listing,code,isin,currency,ex_date::date d,
                   count(*) n,countif(strict_fill::boolean) tradable
            from windows group by all)
            select g.*,a.i,a.amount,a.receipt,c.px,c.prior_px,c.ret,c.vendor_return
            from grouped g join actions a on g.listing=a.id and a.ex_date=g.d
            join cash c on c.market=? and c.id=g.listing and c.ex_date=g.d and c.i=a.i
              and c.amount=a.amount and c.receipt=a.receipt
            join tape t on t.id=a.id and t.i=a.i-1 and t.px=c.prior_px
            where a.events=1 and a.kind='cash' and not a.wrong_unit
            order by tradable desc,n desc,listing,d""", [market]).fetchall()
        expected = db.sql("select count(distinct (id,ex_date)),count(*) from windows").fetchone()
    if (len(rows) != len({(r[0], r[4]) for r in rows})
            or (len(rows), sum(r[5] for r in rows)) != expected):
        raise ValueError("Missing, duplicate or inconsistent actions")
    counts, windows, tradable = Counter(), Counter(), Counter()
    matched = {}
    with (out/f"{market}-events.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow("market id code isin currency ex_date windows strict_fills receipt archive_amount status evidence_dates evidence_amounts sources".split())
        for key, code, isin, unit, day, n, fills, i, cash, receipt, px, prior, ret, vendor in rows:
            amount = Decimal(str(cash))
            if (not 0 < i < len(scope["days"]) or scope["days"][i] != str(day)
                    or not 0 < cash <= .05*prior or not abs((px+cash)/prior-1-ret) < 1e-10
                    or not abs(px/(prior-cash)-1-vendor) <= .0001 or not abs(ret-vendor) <= .0005):
                raise ValueError("Inconsistent dated cash return")
            result, refs = compare(records.get((market, code, isin, unit), []), key, day, amount)
            if result == "matched":
                matched[key, day] = (receipt, str(amount))
            counts[result] += 1
            windows[result] += n
            tradable[result] += fills
            writer.writerow([market,key,code,isin,unit,day,n,fills,receipt,amount,result,
                             *(" | ".join(str(r[j]) for r in refs) for j in (0,1,3))])
    # Preserve failed fills too. Filtering them before ranking would leak future prices.
    exported = 0
    with source.open(newline="") as stream, (out/f"{market}-matched.csv").open("w", newline="") as dest:
        reader = csv.DictReader(stream)
        writer = csv.writer(dest)
        writer.writerow([*reader.fieldnames, "receipt", "archive_amount"])
        for row in reader:
            event = int(row["id"]), date.fromisoformat(row["ex_date"])
            if event in matched:
                writer.writerow([*row.values(), *matched[event]])
                exported += 1
    if exported != windows["matched"]:
        raise ValueError("Mismatch in matched signal export")
    return dict(events=counts, windows=windows, strict_fills=tradable)


def build(history, package, review, candidates, registry, out):
    checked(package/"execution.json", PARENT)
    checked(review/"sensitivity.parquet", TAPE)
    meta = json.loads((package/"execution.json").read_text())
    registry_digest = fingerprint(registry)
    records = evidence(registry, review/"issuer_checks.csv")
    out.mkdir(mode=0o700, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {m: pool.submit(verify, m, history, package, review, candidates, out,
                               records, meta["markets"][m]) for m in INPUTS}
        result = {m: job.result() for m, job in jobs.items()}
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_csv(str(out/"*-events.csv"), header=True, all_varchar=True).create_view("events")
        db.sql("""select * from events where status not in ('matched','needs evidence')
                  order by market, id, ex_date""").write_csv(str(out/"conflicts.csv"), header=True)
        db.sql("""select market,code,isin,currency,count(*) events,
                  sum(windows::integer) listing_months,sum(strict_fills::integer) entry_closes
                  from events where status='needs evidence' group by all
                  order by entry_closes desc,market,code,isin""").write_csv(str(out/"issuer-queue.csv"), header=True)
    checked(registry, registry_digest)
    report = dict(parent=PARENT, evidence=registry_digest, checks=ISSUER_CHECKS, markets=result,
                  outputs={file.name: fingerprint(file) for file in sorted(out.glob("*.csv"))})
    (out/"summary.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    print(result)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
