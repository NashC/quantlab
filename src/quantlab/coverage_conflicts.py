"""Explain action-screen mismatches without changing prices or admitting listings."""
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import zlib

from quantlab import coverage_actions as actions, coverage_gaps, explore_inputs
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def _severity(bp):
    return "over_100" if bp > 100 else "over_10_to_100" if bp > 10 else "over_1_to_10"


def _intervals(days, currency, bars, dividends, splits, count):
    expected = actions._diagnose(days, currency, bars, dividends, splits, count)["failures"]
    prices = {bar["date"]:bar for bar in bars}
    cash = {row["date"]:Decimal(row["unadjustedValue"]) for row in dividends}
    ratios = {}
    for row in splits:
        numerator, denominator = map(Decimal,row["split"].split("/"))
        ratios[row["date"]] = numerator / denominator
    results = []
    for before, day in zip(days,days[1:]):
        prev, curr = prices[before], prices[day]
        p, q = Decimal(prev["close"]), Decimal(curr["close"])
        a, b = Decimal(prev["adjusted_close"]), Decimal(curr["adjusted_close"])
        payment = cash.get(day,0)
        delta = ((q+payment)*ratios.get(day,1)*a-b*p)*10000
        if abs(delta) <= p*a:
            continue
        kind = "cash" if payment else "split" if day in ratios else "other"
        clues = []
        # Some adjusted series scale the previous close by (P-D)/P.
        # Report every consistent convention; agreement cannot establish intent.
        if payment and p>payment and abs(q*a-b*(p-payment))*10000 <= a*(p-payment):
            clues.append("prior_close_factor")
        # Compare the alternative base Q on every positive cash event. Keep
        # both matches where the available precision cannot distinguish them.
        ex_gap = None
        if payment and q>payment:
            numerator = q*q*a-b*p*(q-payment)
            denominator = a*p*(q-payment)
            ex_gap = numerator*10000/denominator
            if abs(numerator)*10000 <= denominator:
                clues.append("ex_close_factor")
        if kind != "other" and abs(q*a-b*p)*10000 <= a*p:
            clues.append("unchanged_raw_return")
        factor_gap = (q/(p-payment)-b/a)*10000 if payment and p>payment else None
        bp = delta/(p*a)
        results.append(dict(day=day,kind=kind,gap_bp=float(bp),severity=_severity(abs(bp)),matches=clues,
                            ex_factor_gap_bp=float(ex_gap) if ex_gap is not None else None,
                            factor_gap_bp=float(factor_gap) if factor_gap is not None else None))
    require(Counter("other" if r["kind"]=="other" else "event" for r in results)==expected,
            "Mismatch with original action screen")
    return results


def summary(directory):
    directory = Path(directory)
    original = actions.summary(directory)
    pending = {(r["market"],r["code"]):r for r in original["listings"] if r["failures"]}
    raw = explore_inputs._read(directory/(coverage_gaps.PANEL+".json"),64<<20)
    require(digest(raw)==original["panel"], "Panel changed")
    markets = json.loads(raw)["markets"]
    counts, patterns, severities, buckets, kinds = (Counter() for _ in range(5))
    listings = []
    with closing(sqlite3.connect((directory.parent/"archive.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db, \
         closing(sqlite3.connect((directory/"panels.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as cache:
        for key,payload,sha in cache.execute("SELECT key,payload,sha FROM panels"):
            require(digest(key.encode()+payload)==sha, "Changed cache row")
            row = json.loads(zlib.decompress(payload))
            if row["holds"]!={actions.HOLD:1}:
                continue
            _,market,code = row["refs"][0][1].split(" ",2)
            if (market,code) not in pending:
                continue
            reference = pending.pop((market,code))
            segment = markets[market]
            _,data = actions._rows(db,row["refs"],market,segment)
            errors = _intervals(segment["days"],segment["currency"],*data,row["actions"])
            require(len(errors)==sum(reference["failures"].values()),"Changed interval count")
            peak = max(errors,key=lambda e:abs(e["gap_bp"]))
            counts[market]+=1
            severities[peak["severity"]]+=1
            for e in errors:
                kinds[e["kind"]]+=1
                patterns[" + ".join(e["matches"]) or "unresolved"]+=1
            category = "mixed" if len(reference["failures"])==2 else (
                "other_only" if "other" in reference["failures"] else "event_only")
            buckets[category]+=1
            listings.append(dict(market=market,code=code,category=category,
                                 ambiguous_intervals=sum(len(e["matches"])>1 for e in errors),
                                 peak_abs_bp=abs(peak["gap_bp"]),intervals=errors))
    require(not pending and len(listings)==original["totals"]["conflicts"], "Missing conflict details")
    return dict(panel=original["panel"],new_general_admissions=0,research_authorized=False,
                ambiguous_intervals=sum(r["ambiguous_intervals"] for r in listings),
                markets=dict(counts),listing_types=dict(buckets),listing_peak_bp=dict(severities),
                interval_types=dict(kinds),interval_matches=dict(patterns),
                policy="Local gross minus adjusted in bp. Alternative conventions within 1 bp are hypotheses only.",
                listings=sorted(listings,key=lambda r:(-r["peak_abs_bp"],r["market"],r["code"])))


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    print(json_bytes(summary(parser.parse_args().directory)).decode(),end="")
