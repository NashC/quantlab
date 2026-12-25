"""Fixed, exploratory calendar comparisons with strict trading at every rebalance."""
from collections import defaultdict
import json
from hashlib import sha256
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import leg, schedule
from quantlab.gold_market_rebuild import build, UNITS
from quantlab.gold_reviewed import PARENT

RULES = (("momentum_63", 0, -1), ("reversal_63", 0, 1), ("volatility_63", 1, 1))


def audit(result, selected, fills, end, tape, days, marks):
    """Independently trace outgoing and incoming holdings through the final mark."""
    if (not fills or fills != sorted(set(fills)) or not 0 < fills[0] <= fills[-1] <= end < len(days)
            or set(result["orders"]) != {days[i] for i in fills}):
        raise ValueError("Unexpected trading schedule")
    expected = {}
    trades = held = 0
    used = []
    for start, stop in zip(fills, fills[1:] + [end], strict=True):
        order = result["orders"][days[start]]
        ids = {str(k): code for k, code, _ in selected[start]}
        if (order["signal"] != days[start-1] or len(selected[start]) != 3 or len(ids) != 3
                or order["ids"] != ids or "weights" in order):
            raise ValueError("Invalid ranking window")
        for key, code, _ in selected[start]:
            for i in range(start, stop+1):
                if i in fills:
                    if i not in tape[key]:
                        raise ValueError("Missing traded entry or sale")
                    trades += 1
                if i > start:
                    if i in tape[key]:
                        expected[str(key), i-fills[0]] = tape[key][i][0]
                    else:
                        expected[str(key), i-fills[0]] = marks[key, i]
                        used.append((key, code, i))
                    held += 1
                else:
                    expected.setdefault((str(key), i-fills[0]), 0.)
    actual = {(k, i): r for k, path in result["values"].items() for i, r in path.items()}
    if expected != actual or result["events"] or sorted(result.get("used_marks", [])) != sorted(used):
        raise ValueError("Unverified execution or holding return")
    return dict(trade_checks=trades, holding_checks=held, calendar_marks=len(used))


def simulate(days, data, eligible, directory, strict, *, diagnostics=False):
    by_asset = defaultdict(list)
    for (day, key), score in eligible.items():
        by_asset[day, directory[key]["asset_class"]].append((key, directory[key]["code"], score))
    tape = defaultdict(dict)
    marks, last = {}, {}
    for key in {k for _, k in eligible}:
        prices, returns = data[key]
        tape[key] = {i: (r, prices[i]) for i, r in returns.items() if (key, days[i]) in strict}
        marks.update({(key, i): r for i, r in returns.items() if i not in tape[key]})
        if prices:
            last[str(key)] = max(prices)
    for year in range(2011, 2021):
        for freq in ("monthly", "quarterly"):
            plan = dict(start=year, end=year, count=3, frequency=freq, estimate=False)
            fills, end = schedule(days, plan)
            for asset in ("Common Stock", "ETF"):
                for rule, col, sign in RULES:
                    chosen = {}
                    for j in fills:
                        rows = by_asset[days[j], asset]
                        ordered = sorted(rows, key=lambda r: (sign*r[2][col], r[0]))
                        chosen[j] = sorted((key, code, len(rows)) for key, code, _ in ordered[:3])
                    result = leg(chosen, rule, plan, dict(days=days, last=last), fills, end, tape, {}, mark_returns=marks)
                    record = dict(year=year, frequency=freq, asset=asset, rule=rule)
                    if "blocker" in result:
                        if diagnostics:
                            record["blocker"] = result["blocker"]
                        record.update(status=result["blocker"]["kind"], reason=result["reason"])
                    else:
                        checks = audit(result, chosen, fills, end, tape, days, marks)
                        record.update(status="complete", days=days[fills[0]:end+1], legs=[result], **checks)
                    yield record


def replay(market, listings, base, revised, data, before, after, root, out):
    directory = {int(r["id"]): r for r in listings}
    keys = sorted({k for _, k in before.keys() | after.keys()})
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet(str(root/"bars-*.parquet"), union_by_name=True).create_view("bars")
        strict = {(k, base[i]) for k, i in db.execute("""
            select id,i from bars where id in (select unnest(?)) and status=9
            and not recovered and not unmatched and ret > -1 and isfinite(ret)
            and px>0 and adj>0 and volume>0 and isfinite(px*volume) and isfinite(adj)
        """, [keys]).fetchall()}
    trials = []
    for old, new in zip(simulate(base, data[0], before, directory, strict),
                        simulate(revised, data[1], after, directory, strict), strict=True):
        if any(old[k] != new[k] for k in ("year", "frequency", "asset", "rule")):
            raise ValueError("Unmatched trial")
        new.update(original=old["status"], market=market, currency=UNITS[market])
        trials.append(new)
    (out/f"{market}-trials.json").write_text(json.dumps(trials, allow_nan=False, sort_keys=True))


TRIALS = {
    "BK": "723a75ce23607084b81a9f26e98ecd7b3b0b85f16724fcde926e499a33a18c6c",
    "PSE": "9a5a9b505c268c55395f4b46476761f9b01eb0fe537ff880410280403df95c0c",
    "RO": "fd950a4b5304e788e13d8a79d62087d408ddf142c5bb35d0116b1d372a615faf",
}


def catalog(folder, parent):
    if parent != PARENT:
        raise ValueError("Changed calendar parent")
    rows = []
    for market, digest in TRIALS.items():
        raw = (folder/f"{market}-trials.json").read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Unverified calendar trial")
        rows.extend(json.loads(raw))
    return rows


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]), replay=replay)
