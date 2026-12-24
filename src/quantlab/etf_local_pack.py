"""Build the private discovery-only browser input from a standalone Worker 3 snapshot."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

import duckdb
import numpy as np


def series(path):
    with duckdb.connect(":memory:") as db:
        return db.read_parquet(str(path)).df().set_index("session").sort_index()


def market(data, fallback, first, last):
    prices = data.loc[first:last]
    if prices.index.has_duplicates or prices.index[-1].year > 2020:
        raise ValueError("Check discovery dates")
    alt = fallback.loc[prices.index, prices.columns]
    columns = {}
    for name in sorted(prices.columns):
        values = prices[name].to_numpy()
        extra = alt[name].to_numpy()
        column = values.tolist()
        for i in np.flatnonzero(~np.isfinite(values)):
            column[i] = [float(extra[i])] if np.isfinite(extra[i]) else None
        columns[name] = column
    columns["CASH0"] = [0] * len(prices)
    return dict(days=list(prices.index.strftime("%Y-%m-%d")), columns=columns)


def build(root):
    folder = root / "expanded-v1"
    early = series(root / "sector-discovery/panel.parquet")
    panels = dict(early=market(early, early, "2001", "2010"),
                  late=market(series(folder/"returns.parquet"), series(folder/"fallback.parquet"), "2011", "2020"))
    menus = {}
    for name in ("sectors", "earlier", "liquid", "broad", "exposure_check"):
        period = "early" if name == "earlier" else "late"
        panel = panels[period]
        days = set(panel["days"])
        counts, risk, targets = {}, {}, {}
        with (folder / (name+"_counts.csv")).open() as f:
            for day, screen, used in csv.reader(list(f)[1:]):
                if day not in days or day in counts or not 0 < int(used) <= int(screen):
                    raise ValueError("Invalid universe count")
                counts[day] = [int(screen), int(used)]
        with (folder / (name+"_risk.csv")).open() as f:
            for day, arm, forecast, fraction in csv.reader(list(f)[1:]):
                if day not in counts or not 0 <= float(fraction) <= 1:
                    raise ValueError("Invalid forecast")
                risk.setdefault(day, {})[arm] = [float(forecast), float(fraction)]
        with (folder / (name+"_orders.csv")).open() as f:
            for r in csv.DictReader(f):
                day, signal, code = r["fill"], r["signal"], r["code"]
                if day not in counts or signal >= day or code not in panel["columns"]:
                    raise ValueError("Invalid order")
                when, weights = targets.setdefault(r["model"], {}).setdefault(day, [signal, {}])
                if when != signal or code in weights or float(r["weight"]) <= 0:
                    raise ValueError("Invalid target")
                weights[code] = float(r["weight"])
        if len(counts) != 120 or len(targets) != 14 or any(abs(sum(w.values())-1)>1e-9
                for history in targets.values() for _, w in history.values()):
            raise ValueError("Incomplete targets")
        menus[name] = dict(period=period, counts=counts, risk=risk, targets=targets)
    return dict(panels=panels, menus=menus)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    content = json.dumps(build(args.snapshot), allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    with os.fdopen(os.open(args.destination, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), "wb") as out:
        out.write(content)
    print(hashlib.sha256(content).hexdigest())
