"""Read-only comparison of the reviewed Wave 20 panel against existing study scopes.

The source panel screens local prices and endpoints. It does not grant evidence
of historical membership, total returns or cross-market currency conversion.
"""
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
import zlib

import exchange_calendars as xc

from quantlab import explore_inputs, pilot_projection, stock_archive_screen, stock_long_actions, stock_multiyear
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.security_registry import valid_isin

PANEL = "050873ddb1bedbdbfc32cdd5424bcd620e5b8e65279c0cc241c48b44c2260f35"
_MARKETS = {"US": ("USD", None), "TO": ("CAD", "XTSE"), "XETRA": ("EUR", "XETR")}


def _sessions(market):
    calendar = _MARKETS[market][1]
    if calendar is None:
        return stock_archive_screen.sessions()
    dates = xc.get_calendar(calendar).sessions_in_range("2024-12-01", "2025-12-31")
    first = next(i for i, d in enumerate(dates) if d.year == 2025)
    return [d.date().isoformat() for d in dates[first-1:]]


def _validate_rows(market, segment):
    days, rows = segment["days"], segment["items"]
    require(len(rows) == len({r["code"] for r in rows}) == len({r["isin"] for r in rows}),
            "Ambiguous listing")
    for row in rows:
        code = row["code"]
        require(code and valid_isin(row["isin"]) and row["population"] in ("active", "delisted")
                and (market == "US" or row["population"] == "active"), "Invalid listing")
        require(not row["holds"] and row["actions"] == 0 and len(row["closes"]) == len(days)
                and all(Decimal(v).is_finite() and Decimal(v)>0 for v in row["closes"]),
                "Invalid action-free series")
        require([job for _,job,_ in row["refs"]] ==
                [f"{kind} {market} {code}" for kind in ("eod","div","splits")]
                and all(0 < i <= segment["checkpoint"] and re.fullmatch("[0-9a-f]{64}",sha)
                        for i,_,sha in row["refs"]), "Invalid original receipts")


def _screen(market, segment, verified):
    days, rows = segment["days"], segment["items"]
    require(segment["currency"] == _MARKETS[market][0] and days == _sessions(market),
            "Incorrect currency or calendar")
    _validate_rows(market, segment)
    admitted = []
    for row in rows:
        code = row["code"]
        if verified is not None and market == "US" and code in stock_multiyear.NAMES:
            require(row["isin"] == stock_long_actions.ISINS[code] and row["population"] == "active"
                    and days == verified["days"] and segment["checkpoint"] == pilot_projection.COUNT
                    and segment["lineage"] == verified["lineage"]
                    and all(verified["receipts"].get(job) == sha for _,job,sha in row["refs"])
                    and all(Decimal(a) == b for a,b in zip(row["closes"], verified["prices"][code], strict=True))
                    and not any(e["security_id"] == code for e in verified["events"]),
                    "Reviewed stock evidence differs")
            admitted.append(code)
    blockers = ["Dated identity, membership and exits", "Independent action and adjustment review"]
    if market != "US":
        blockers.append("Local currency only. Common reporting requires FX histories.")
    elif verified is None:
        blockers.append("Existing stock study not checked")
    return dict(candidates=len(rows), currency=segment["currency"], first=days[0], last=days[-1],
                sessions=len(days), checkpoint=segment["checkpoint"], admitted=len(admitted),
                admitted_symbols=sorted(admitted), price_only=len(rows)-len(admitted),
                delisted=sum(r["population"]=="delisted" for r in rows),
                holds=segment["holds"], excluded=None, blockers=blockers)


def _exclusions(path, markets):
    """Recount distinct rejects. Multiple hold reasons can affect the same instrument."""
    require(path.is_file() and not path.is_symlink(), "Expected local price cache")
    accepted = {m:{row["code"]:row for row in segment["items"]} for m,segment in markets.items()}
    rejected = {m:set() for m in markets}
    seen = {m:set() for m in markets}
    reasons = {m:Counter() for m in markets}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        for key, payload, sha in db.execute("SELECT key,payload,sha FROM panels"):
            require(digest(key.encode()+payload) == sha, "Changed cache row")
            row = json.loads(zlib.decompress(payload))
            _, market, code = row["refs"][0][1].split(" ",2)
            require(market in markets and code not in seen[market], "Mixed cache versions")
            seen[market].add(code)
            if not row["holds"]:
                item = accepted[market].get(code)
                require(item is not None and all(row.get(field)==item[field]
                        for field in ("refs","closes","actions")), "Price cache differs from source panel")
            if row["holds"]:
                rejected[market].add(code)
                reasons[market].update(row["holds"].keys())
    result = {}
    for market, p in markets.items():
        ids = p["holds"].get("identifier", 0)
        reasons[market]["identifier"] += ids
        require(seen[market]-rejected[market] == {r["code"] for r in p["items"]}
                and reasons[market] == Counter(p["holds"]), "Panel and cache differ")
        result[market] = len(rejected[market])+ids
    return result


def summary(path, *, verify_stock=False, cache=None):
    raw = explore_inputs._read(Path(path), 64<<20)
    require(digest(raw) == PANEL, "Unexpected Wave 20 panel")
    packet = json.loads(raw)
    markets = packet["markets"]
    require(packet["research_authorized"] is False and packet["policy"] == "price-windows-2"
            and markets.keys() == _MARKETS.keys(), "Unrecognized price screen")
    verified = stock_multiyear.panel() if verify_stock else None
    if verified is not None:
        stock_multiyear.histories(verified)
    results = {m:_screen(m, p, verified) for m,p in markets.items()}
    if cache is not None:
        for m, count in _exclusions(Path(cache), markets).items():
            results[m]["excluded"] = count
    return dict(panel=PANEL, markets=results, research_authorized=False, new_admissions=0,
                stock_verified=verify_stock,
                scope="Admitted names apply only to the existing fixed US study. "
                      "Exclusions are within prefiltered markets. Hold counts overlap.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",type=Path)
    parser.add_argument("--cache",type=Path)
    parser.add_argument("--verify-stock",action="store_true")
    args = parser.parse_args()
    print(json_bytes(summary(args.panel, verify_stock=args.verify_stock, cache=args.cache)).decode(),end="")
