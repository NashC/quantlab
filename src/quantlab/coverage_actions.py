"""Read-only Wave 21 action triage. A same-provider match never promotes a listing."""
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import zlib

from quantlab import coverage_gaps, explore_inputs
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

HOLD = "action terms required"


def _diagnose(days, currency, bars, dividends, splits, count):
    """Compare simple gross local returns to adjusted returns within one basis point."""
    require(len(days)>1 and days==sorted(set(days)), "Expected ordered distinct sessions")
    prices = {r["date"]: r for r in bars}
    require(sorted(prices) == days and len(prices) == len(bars), "Incomplete daily bars")
    events = {r["date"] for r in dividends + splits}
    require(events <= prices.keys() and len(events) == count == len(dividends)+len(splits),
            "Overlapping, off-calendar or missing actions")
    cash = {}
    for row in dividends:
        amount = row.get("unadjustedValue")
        require(row.get("currency") == currency and type(amount) in (Decimal, int)
                and Decimal(amount).is_finite() and amount > 0, "Check local dividend terms")
        cash[row["date"]] = amount
    factors = {}
    for row in splits:
        up, down = map(Decimal, row["split"].split("/"))
        require(up.is_finite() and down.is_finite() and min(up, down)>0, "Check split terms")
        factors[row["date"]] = up/down
    failures = Counter()
    for before, after in zip(days,days[1:]):
        prev, curr = prices[before], prices[after]
        c, a = Decimal(prev["close"]), Decimal(prev["adjusted_close"])
        d, b = Decimal(curr["close"]), Decimal(curr["adjusted_close"])
        require(all(x.is_finite() and x>0 for x in (c,a,d,b)), "Missing price")
        gross = (d+cash.get(after,0))*factors.get(after,1)
        if abs(gross*a-b*c)*10000 > c*a:
            failures["event" if after in events else "other"] += 1
    cash.pop(days[0],None)
    factors.pop(days[0],None)
    return dict(dividends=len(cash), splits=len(factors), anchor=days[0] in events,
                failures=dict(failures))


def _rows(db, refs, market, segment):
    require(len(refs)==3, "Missing endpoint")
    code = refs[0][1].split(" ",2)[2]
    days = segment["days"]
    data = []
    for (i,job,sha),kind in zip(refs,("eod","div","splits"),strict=True):
        require(job==f"{kind} {market} {code}" and 0<i<=segment["checkpoint"], "Wrong listing")
        found = db.execute("SELECT original_zlib FROM responses WHERE rowid=? AND job=? AND sha256=?",
                           (i,job,sha)).fetchone()
        require(found is not None, "Missing frozen response")
        raw = zlib.decompress(found[0])
        require(digest(raw)==sha, "Changed original response")
        data.append([r for r in json.loads(raw,parse_float=Decimal) if days[0]<=r["date"]<=days[-1]])
    return code, data


def summary(directory):
    directory = Path(directory)
    screened = coverage_gaps.summary(directory)
    raw = explore_inputs._read(directory/(coverage_gaps.PANEL+".json"),64<<20)
    require(digest(raw)==coverage_gaps.PANEL, "Panel changed")
    markets = json.loads(raw)["markets"]
    groups = {m:Counter() for m in markets}
    listings = []
    archive = directory.parent/"archive.sqlite"
    require(archive.is_file() and not archive.is_symlink(), "Expected adjacent frozen archive")
    with closing(sqlite3.connect(archive.resolve().as_uri()+"?mode=ro",uri=True)) as db, \
         closing(sqlite3.connect((directory/"panels.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as cache:
        for key,payload,sha in cache.execute("SELECT key,payload,sha FROM panels"):
            require(digest(key.encode()+payload)==sha, "Changed cache row")
            row = json.loads(zlib.decompress(payload))
            if row["holds"]!={HOLD:1}:
                continue
            market = row["refs"][0][1].split(" ",2)[1]
            segment = markets[market]
            code,data = _rows(db,row["refs"],market,segment)
            detail = _diagnose(segment["days"],segment["currency"],*data,row["actions"])
            n,s = detail["dividends"],detail["splits"]
            kind = ("both" if n else "split_only") if s else ("cash_only" if n else "anchor_only")
            status = "conflicts" if detail["failures"] else "within_tolerance"
            groups[market].update({kind:1,status:1,"dividends":n,"splits":s,"anchors":int(detail["anchor"])})
            listings.append(dict(market=market,code=code,status=status,**detail))
    for m,g in groups.items():
        require(g["conflicts"]+g["within_tolerance"]==screened["markets"][m]["groups"].get(HOLD,0),
                "Inconsistent action coverage")
    return dict(panel=coverage_gaps.PANEL, new_general_admissions=0,research_authorized=False,
                totals=dict(sum(groups.values(),Counter())),markets={m:dict(g) for m,g in groups.items()},
                listings=sorted(listings,key=lambda r:(r["market"],r["code"])),
                policy="2025 close plus unadjusted local cash, split ratio on effective day, 1 bp per interval. "
                       "Prior close events excluded. Independent terms and identity checks still required.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    args = parser.parse_args()
    print(json_bytes(summary(args.directory)).decode(),end="")
