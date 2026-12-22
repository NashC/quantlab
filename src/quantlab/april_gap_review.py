"""Read-only April 6, 2023 US ETF gap review. Pipe the pinned FINRA file to stdin.

curl -fsS https://cdn.finra.org/equity/regsho/daily/CNMSshvol20230406.txt |
    .venv/bin/python -IB -m quantlab.april_gap_review RUN_SHA256
Use --details only with private output. The module itself makes no network calls.
"""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import re
import sys

from quantlab import archive_catalog, archive_matrix, historian, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_inputs import _read
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.historian import require

DAY = "2023-04-06"
FINRA = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol20230406.txt"
PIN = "63a5cf9648c032c07f7d06912fa765ec718d106c48ab66c1df7912dc189bad26"
CALENDAR = ("https://ir.theice.com/press/news-details/2021/"
            "NYSE-Group-Announces-2022-2023-and-2024-Holiday-and-Early-Closings-Calendar/default.aspx")
RETRIES = Path.home()/".quantlab/history/direction-review-april6-2023-v1"


def finra(raw):
    require(digest(raw) == PIN, "Unexpected FINRA file")
    lines = raw.decode("ascii").splitlines()
    require(len(lines) >= 3 and lines[0] == "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market"
            and lines[-1] == str(len(lines)-2), "Invalid FINRA layout or trailer")
    positive = set()
    for line in lines[1:-1]:
        day, code, short, exempt, total, market = line.split("|")
        require(day == "20230406" and code and market and
                all(v.isdigit() for v in (short, exempt, total)), "Invalid daily volume evidence")
        if int(total) > 0:
            positive.add(code)
    return positive


def retry(folder, code, original):
    require(re.fullmatch("[A-Z0-9]+", code), "Unsupported symbol for receipt comparison")
    path = folder/(code+".json")
    if not path.exists():
        return "unavailable"
    job = "eod US "+code
    intent = json.loads(_read(folder/(code+".intent"), 4096))
    receipt = json.loads(_read(path, 32 << 20))
    meta = receipt["meta"]
    require(intent["job"] == job == meta["job"] and intent["original"] == original
            and meta["status"] == "ok" and intent["plan"] == receipt["plan"]
            and intent["day"] == meta["reserved"][:10], "Different retry or original receipt")
    rows = historian.original(base64.b64decode(receipt["zlib"], validate=True), meta["sha256"])
    counts = Counter(row["date"] for row in rows)
    require(counts["2023-04-05"] == counts["2023-04-10"] == 1 and counts[DAY] <= 1,
            "Incomplete or duplicate retry window")
    return "row_returned_review" if counts[DAY] else "gap_repeated"


def cohort(db, days, codes):
    require(days == sorted(set(days)) and DAY in days and days.index(DAY) > 0 and
            days[days.index(DAY)-1:days.index(DAY)+2] == ["2023-04-05", DAY, "2023-04-10"],
            "Window lacks the expected holiday boundary")
    # An exact set of sessions handles duplicate rows without masking another hole.
    rows = db.execute("""
        WITH all_prices AS (
            SELECT *, count(*) OVER (PARTITION BY code) AS captures
            FROM receipts WHERE market='US' AND kind='eod'
        )
        SELECT r.code, max(r.captures), min(r.sha256),
               count(*) - count(distinct p.session),
               count(*) FILTER (WHERE p.session IN ('2023-04-05','2023-04-10')
                   AND p.close_price>0 AND p.volume>0)
        FROM all_prices r JOIN prices p USING(id)
        WHERE market='US' AND kind='eod' AND r.code IN (SELECT unnest(?))
            AND p.session IN (SELECT unnest(?::DATE[]))
        GROUP BY r.code HAVING count(distinct p.session)=?
            AND count(*) FILTER (WHERE p.session=?)=0 ORDER BY r.code
    """, [codes, days, len(days)-1, DAY]).fetchall()
    require(all(r[1] == 1 for r in rows), "Ambiguous price receipts")
    return rows


def audit(run, raw):
    positive = finra(raw)
    receipt = archive_matrix._get(DEFAULT_ROOT/"archive-runs", run)
    key = receipt["plan"]["matrix"]
    packet, _ = archive_matrix._load(DEFAULT_ROOT/"archive-matrices", key)
    require(receipt["creator"] == packet["creator"] and receipt["research_authorized"] is False
            and packet["research_authorized"] is False, "Different exploratory receipt")
    items = {r["code"]:r for r in packet["instruments"]}
    with archive_catalog.verified_snapshot(world_trade_dates.DEFAULT_DATABASE,
            world_trade_dates.DEFAULT_QUALITY) as (db, (cp, directory)):
        require(packet["source"] == dict(checkpoint=cp, pin=None)
                and set(items) == {r["code"] for r in directory}, "Different archive scope")
        rows = cohort(db, packet["days"], sorted(items))
    require(len(items) == len(packet["instruments"]), "Repeated listing")
    cases = []
    for code, _, original, duplicates, valid in rows:
        item = items[code]
        require(item["state"] == "BLOCKED", "Eligible fund with an unresolved session gap")
        collision = "Duplicate ISIN in US ETF universe" in item["reasons"]
        cases.append(dict(code=code, positive_reported_volume=code in positive,
                          duplicate_isin=collision, valid_neighbors=valid == 2 and duplicates == 0,
                          duplicate_sessions=duplicates,
                          retry=retry(RETRIES, code, original), original_sha256=original,
                          next_step="resolve_identity" if collision else "obtain_raw_bar_and_identity"))
    summary = dict(single_gap=len(cases), reported_volume=sum(r["positive_reported_volume"] for r in cases),
                   duplicate_isin=sum(r["duplicate_isin"] for r in cases),
                   valid_neighbors=sum(r["valid_neighbors"] for r in cases),
                   retry=dict(Counter(r["retry"] for r in cases)), corrections=0)
    return dict(schema=1, date=DAY, run=run, matrix=key, calendar=CALENDAR,
                finra=FINRA, finra_sha256=PIN, summary=summary, cases=cases,
                scope="Symbol-level volume only. No verified identity, close or absence of trading.",
                research_authorized=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    result = audit(args.run, sys.stdin.buffer.read(1 << 20))
    print(json_bytes(result if args.details else result["summary"]).decode())
