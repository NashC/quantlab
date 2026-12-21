"""P55.1–2 Reconcile two retained US ETF screens without reading the live writer.

Counts describe coverage of screened listings, never portfolio eligibility.
Use trusted local snapshots. An envelope checksum alone cannot prove authorship.
"""
from collections import Counter
from datetime import date
from pathlib import Path
import re

from quantlab import explore, world_database as world, world_quality
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

YEARS = (1, 5, 10)


def _load(path, calendars):
    body = world_quality.read_snapshot(path)
    report = body["report"]
    check = report["checkpoint"]
    definition = report["definition"]
    require(report["kind"] == "us_etf_coverage" and report["report_version"] == 1
            and report["projection_verified"] is True and report["research_authorized"] is False
            and check["schema"] == world.SCHEMA and check["screen_version"] == world.SCREEN_VERSION
            and type(check["responses"]) is int and check["responses"] > 0
            and all(re.fullmatch("[0-9a-f]{64}", check[k]) for k in
                    ("source_sha256", "receipt_lineage_sha256", "projection_key")),
            "Unsupported ETF coverage checkpoint")
    require(definition["schedule"] == "XNYS" and definition["venues"] == list(world_quality.VENUES)
            and definition["zero_rule"] == world.ALL_ZERO_BAR_RULE_VERSION
            and definition["sessions_sha256"] == digest(json_bytes(calendars)),
            "Unexpected coverage definition")
    rows = {y:{} for y in YEARS}
    for row in body["index"]:
        y, code = row["years"], row["code"]
        require(type(y) is int and y in rows and isinstance(code, str) and code.strip()
                and code not in rows[y] and row["status"] in ("SCREENED","REVIEW","BLOCK","PARTIAL","UNTOUCHED")
                and type(row["removed"]) is int and row["removed"] >= 0,
                "Invalid or duplicate coverage row")
        for prefix in ("", "preview_"):
            excluded = row[prefix+"excluded"]
            require(isinstance(excluded, dict) and row[prefix+"covered"] is (not excluded),
                    "Conflicting coverage exclusions")
        rows[y][code] = row
    statuses = {k:r["status"] for k,r in rows[1].items()}
    require(len(statuses) == report["funds"] and dict(Counter(statuses.values())) == report["screens"]
            and len(report["windows"]) == len(YEARS), "Incorrect coverage population")
    cohorts = {}
    for window in report["windows"]:
        y = window["years"]
        require(type(y) is int and y in rows and y not in cohorts, "Unexpected coverage horizon")
        index, days = rows[y], calendars[y]
        require((window["opening"],window["through"],window["sessions"]) == (days[0],days[-1],len(days))
                and {k:r["status"] for k,r in index.items()} == statuses,
                "Inconsistent coverage window")
        price = {k for k,r in index.items() if r["covered"]}
        preview = {k for k,r in index.items() if r["preview_covered"]}
        require(window["price_covered"] == len(price) and window["preview_covered"] == len(preview)
                and window["by_screen"] == dict(Counter(statuses[k] for k in price))
                and window["preview_by_original_screen"] == dict(Counter(statuses[k] for k in preview))
                and window["zero_bars_removed"] == sum(r["removed"] for r in index.values()),
                "Inconsistent coverage counts")
        cohorts[y] = dict(price_covered=price, preview_covered=preview,
                          screened_covered={k for k in price if statuses[k] == "SCREENED"})
    return report, rows, cohorts


def compare(previous: Path, current: Path):
    """Return screened raw coverage deltas and other revisions among common listings."""
    end = date(2025, 12, 31)
    calendars = {y:explore.sessions_for(date(end.year-y, 12, 31), end) for y in YEARS}
    try:
        a, old, left = _load(previous, calendars)
        b, new, right = _load(current, calendars)
        first, last = a["checkpoint"], b["checkpoint"]
        require(b["changes"]["previous"] == first and first["responses"] < last["responses"]
                and first["vintage"] == last["vintage"] and a["definition"] == b["definition"]
                and b["changes"]["horizons"].keys() == {"1","5","10"},
                "Expected consecutive coverage snapshots with identical definitions")
        horizons = {}
        for y, days in calendars.items():
            moves = {k:dict(gained=sorted(after-left[y][k]), lost=sorted(left[y][k]-after))
                     for k,after in right[y].items()}
            require(moves == b["changes"]["horizons"][str(y)], "Coverage changes disagree")
            before, after = left[y]["screened_covered"], right[y]["screened_covered"]
            revised = sorted(k for k in (old[y].keys() & new[y].keys()) - (before ^ after)
                             if old[y][k] != new[y][k])
            horizons[str(y)] = dict(before=len(before), after=len(after), revised=revised,
                                    start=days[0], through=days[-1], **moves["screened_covered"])
        return dict(previous=first, current=last, horizons=horizons, research_authorized=False)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid coverage snapshot structure") from exc
