"""Prioritize historical sourcing. Directory presence never establishes past membership."""
from collections import Counter, defaultdict
from hashlib import sha256
import csv
import json
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_silver import PARENT
from quantlab.historian import require
from quantlab.market_intervals import COVERAGE


PILOT = "df59a6034bbc1811fe73c03966c4270d8d4ef1d1a4235c3e67b95dab6ceca72a"
INPUTS = "70798ab77db405dd4854e8b5c13d11f983da671654bcb2745f2c5a619cdfdf05"


def verify_sources(wide, pilot):
    checked(pilot, PILOT)
    require(pilot.parent == wide/"breadth84", "Unexpected directory root")
    files = sorted([*wide.glob("breadth84/*/*/directory.csv"), *wide.glob("history77/*/*/bars-*.parquet")])
    manifest = "".join(f"{f.relative_to(wide)}:{fingerprint(f)}\n" for f in files)
    require(sha256(manifest.encode()).hexdigest() == INPUTS, "Changed directory or history")


def inventory(root, wide, pilot, output):
    checked(root/"execution.json", PARENT)
    verify_sources(wide, pilot)
    meta = json.loads((root/"execution.json").read_bytes())
    data = json.loads(pilot.read_bytes())
    require(data["source"] == COVERAGE and not data["promotions"], "Wrong pilot")
    wanted = defaultdict(set)
    for market, asset, currency, date, n, plans in data["shortages"]:
        require(date <= "2020-12-31", "Cutoff")
        if not n:
            wanted[market, asset, currency].update(plans)
    ends = {(m,k): (last, ids) for m,k,last,ids in data["unresolved_exits"]}
    sources = {}
    queues = []
    exits = []
    with duckdb.connect(config={"threads": 2}) as db:
        for m in sorted({x[0] for x in wanted} | {x[0] for x in ends}):
            directory, = pilot.parent.glob(f"breadth-v*/{m}/directory.csv")
            sources[m] = fingerprint(directory)
            with directory.open() as stream:
                rows = [r for r in csv.DictReader(stream) if r["venue"] == m]
            lookup = {int(r["id"]):r for r in rows}
            require(len(lookup) == len(rows), "Ambiguous directory")
            raw = wide/"history77"/directory.parent.parent.name/m
            db.read_parquet(str(raw/"bars-*.parquet"), union_by_name=True).create_view("b", replace=True)
            scope = meta["markets"][m]
            days = scope["days"]
            require(days[-1] <= "2020-12-31", "Cutoff")
            bounds = {k:last for k,last in db.sql("select id,max(i) from b group by id").fetchall()}
            for key, plans in wanted.items():
                if m != key[0]:
                    continue
                counts = Counter()
                for k,r in lookup.items():
                    if (r["asset_class"], r["currency"]) == key[1:]:
                        group = ("identity review" if r["identity_status"] != "directory_only"
                                 else "raw present" if k in bounds else "check archive")
                        counts[group] += 1
                queues.append(dict(scope=key, plans=sorted(plans), directory=counts))
            for (venue,k),(last,plans) in ends.items():
                if venue != m:
                    continue
                r = lookup[k]
                require(days[scope["last"][str(k)]] == last, "Exit date mismatch")
                later = k in bounds and bounds[k] > scope["last"][str(k)]
                exits.append(dict(market=m, id=k, last=last, plans=plans, code=r["code"],
                                  population=r["population"], later_raw=later, proceeds=None))
    require(len(exits) == len(ends), "Unmapped exits")
    with output.open("x") as stream:
        json.dump(dict(pilot=fingerprint(pilot), directories=sources, queues=queues, exits=exits,
                       promotions=0), stream, sort_keys=True)
    print(len(queues), Counter((x["population"], x["later_raw"]) for x in exits))
    print(sum((Counter(q["directory"]) for q in queues), Counter()))


if __name__ == "__main__":
    inventory(*map(Path, sys.argv[1:]))
