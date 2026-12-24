"""Read-only Wave 21 coverage, mutually exclusive holds and scoped stock replays."""
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import zlib

import exchange_calendars as xc

from quantlab import explore_inputs, explore_studies, explore_studio, market_eligibility
from quantlab import stock_cohort_studio, stock_multiyear
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

PANEL = "fe8ca04cc0a56dae6259342625e30f69cf0894c356791dfb70901e10a339a057"
_EXTRA = {"AS":("EUR","XAMS"), "AU":("AUD","XASX"), "KO":("KRW","XKRX"),
          "LSE":("USD","XLON"), "PA":("EUR","XPAR")}
# Exact existing event baskets, never a combined stock universe.
_EVENTS = (
    "d92f7e7b031d05a01f3da38dda34b423eb3a8daf32fb8e52ca017ab85062015f",
    "7c0772f27c614b0d179dc5620bb3d5035f5cf580787c51619f79d1f460960d03",
    "d5c66edc859968c2d202cd4b6612335bb66e57468883c27e199becf5f765314a",
    "93d631b06fdff0a9243794f2aadf50e0b64fbf4a97c8805f91f5e75635a60cd2",
)


def _overlap(markets):
    ids = Counter(r["isin"] for p in markets.values() for r in p["items"])
    prior = {r["isin"] for m,p in markets.items() if m not in _EXTRA for r in p["items"]}
    return dict(listings=sum(ids.values()), distinct_isins=len(ids),
                cross_listed_isins=sum(n>1 for n in ids.values()),
                extra_listings=sum(len(p["items"]) for m,p in markets.items() if m in _EXTRA),
                extra_distinct_isins=len(ids.keys()-prior))


def _groups(cache, markets):
    counts = market_eligibility._exclusions(cache, markets)
    groups = {m:Counter() for m in markets}
    with closing(sqlite3.connect(cache.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        for key, payload, sha in db.execute("SELECT key,payload,sha FROM panels"):
            require(digest(key.encode()+payload) == sha, "Changed cache row")
            row = json.loads(zlib.decompress(payload))
            if row["holds"]:
                market = row["refs"][0][1].split(" ",2)[1]
                groups[market][" + ".join(sorted(row["holds"]))] += 1
    for market, segment in markets.items():
        if "identifier" in segment["holds"]:
            groups[market]["identifier"] = segment["holds"]["identifier"]
        require(sum(groups[market].values()) == counts[market], "Overlapping exclusion groups")
    return groups


def _match(segment, evidence):
    items = {item["code"]:item for item in segment["items"]}
    days = evidence["days"]
    require(evidence["receipt_lineage"] == segment["lineage"] and days[0] in segment["days"],
            "Mismatched event window")
    start = segment["days"].index(days[0])
    require(segment["days"][start:start+len(days)] == days, "Nonconsecutive event dates")
    matches = []
    for s in sorted(items.keys() & set(evidence["symbols"])):
        item = items[s]
        require(item["isin"] == evidence["evidence"][s]["isin"]
                and all(evidence["receipts"].get(job) == sha for _,job,sha in item["refs"])
                and all(Decimal(x) == Decimal(y) for x,y in zip(
                    item["closes"][start:start+len(days)],evidence["prices"][s], strict=True)),
                "Event evidence differs from saved prices")
        matches.append(s)
    return matches


def _events(segment):
    results = []
    for receipt in _EVENTS:
        saved = explore_studies._get(explore_studio.DEFAULT_ROOT/"stock-cohorts", receipt)
        stock_cohort_studio.verify_packet(saved)
        row = saved["evidence"]
        results.append(dict(receipt=receipt, first=row["days"][0], last=row["days"][-1],
                            matched=_match(segment, row), full_basket=row["symbols"]))
    return results


def summary(directory, *, verify_studies=False):
    directory = Path(directory)
    raw = explore_inputs._read(directory/(PANEL+".json"),64<<20)
    require(digest(raw)==PANEL, "Unexpected Wave 21 price panel")
    packet = json.loads(raw)
    markets = packet["markets"]
    require(packet["research_authorized"] is False and packet["policy"]=="price-windows-2"
            and set(markets)==market_eligibility._MARKETS.keys() | _EXTRA.keys(), "Unexpected scope")
    groups = _groups(directory/"panels.sqlite", markets)
    verified = stock_multiyear.panel() if verify_studies else None
    if verified is not None:
        stock_multiyear.histories(verified)
    results = {}
    for market, p in markets.items():
        if market in _EXTRA:
            market_eligibility._validate_rows(market, p)
            currency, exchange = _EXTRA[market]
            cal = xc.get_calendar(exchange)
            sessions = cal.sessions_in_range("2025-01-01","2025-12-31")
            days = [d.date().isoformat() for d in (cal.previous_session(sessions[0]), *sessions)]
            require(p["currency"] == currency and p["days"] == days, "Unexpected calendar or currency")
        else:
            checked = market_eligibility._screen(market,p,verified)
            if market == "US":
                fixed = checked["admitted_symbols"]
        results[market] = dict(candidates=len(p["items"]), currency=p["currency"],
                               excluded=sum(groups[market].values()), groups=dict(groups[market]))
    events = _events(markets["US"]) if verify_studies else []
    matched = set(fixed).union(*(r["matched"] for r in events))
    return dict(panel=PANEL, markets=results, **_overlap(markets),
                exclusions=dict(sum(groups.values(),Counter())), studies_verified=verify_studies,
                fixed_multiyear=fixed, event_baskets=events, matched_us_symbols=sorted(matched),
                new_general_admissions=0, research_authorized=False,
                limitations=["Quote listings can share an ISIN across markets.",
                             "Identifier holds count rejected listing rows without deduplicating securities.",
                             "An existing basket match applies only inside that complete basket and date range.",
                             "Dated identity, exit evidence and independent actions remain required. "
                             "Foreign markets also require local accounting and currency alignment."])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--verify-studies",action="store_true")
    args = parser.parse_args()
    print(json_bytes(summary(args.directory, verify_studies=args.verify_studies)).decode(),end="")
