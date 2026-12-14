"""Measure saved EODHD responses and model the known history queue offline."""

import argparse
import json
import math
import sqlite3
import statistics
import sys
import time
import zlib
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from quantlab import historian as h, historian_daily as worker

SLOTS = 182  # 200 configured slots less 18 for the other jobs.
HOURS = 20


@contextmanager
def archive_snapshot(path):
    """Keep the read transaction short so the downloader can commit between groups."""
    with closing(h.connection(path)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA busy_timeout=250")
        db.execute("PRAGMA temp_store=MEMORY")
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: time.monotonic() >= deadline, 10000)
        db.execute("BEGIN")
        yield db


def inventory(db):
    catalogue = h.catalog(db)
    directories = db.execute("""SELECT job,reserved,received,compressed_bytes,rows,sha256
        FROM inventory WHERE job='exchanges' OR job GLOB 'active *' OR job GLOB 'delisted *'""").fetchall()
    pending = set(catalogue) - {r[0] for r in directories}
    extra = h.addressable(db)
    # Match the downloader's market/code deduplication, including encoded ampersands.
    placeholders = ",".join("?" for _ in extra)
    addresses, supported, ambiguous = db.execute(f"""
        SELECT count(*),coalesce(sum(n),0),count(*) FILTER (WHERE n>1) FROM (
            SELECT count(*) n FROM listings WHERE supported=1 OR code IN ({placeholders})
            GROUP BY market,code)""", tuple(extra)).fetchone()
    listings = db.execute("SELECT count(*) FROM listings").fetchone()[0]
    # Use the covering job index. Keep the large payloads out of the queue count.
    started, complete, saved = db.execute("""
        SELECT count(*),count(*) FILTER (WHERE n=3),coalesce(sum(n),0) FROM (
            SELECT count(*) n FROM responses
            WHERE job GLOB 'eod *' OR job GLOB 'div *' OR job GLOB 'splits *'
            GROUP BY substr(job,instr(job,' ')+1))""").fetchone()
    h.require(started <= addresses, "Unexpected history count, verify the archive")
    page_count, = db.execute("PRAGMA page_count").fetchone()
    page_size, = db.execute("PRAGMA page_size").fetchone()
    progress = dict(responses=len(directories)+saved, directories_saved=len(directories),
                    catalogue_sha256=h.digest(json.dumps(sorted((r[0],r[5]) for r in directories)).encode()),
                    pending_directories=sorted(pending), empty_directory_jobs=sorted(r[0] for r in directories if not r[4]),
                    catalogue_pending=len(pending), money_pending=sum(j.endswith(" MONEY") for j in pending),
                    empty_directories=sum(r[4] == 0 for r in directories),
                    listings=listings, unsupported=listings-supported, addresses=addresses,
                    ambiguous_addresses=ambiguous, complete_trios=complete, partial_trios=started-complete,
                    history_responses=saved, known_history_calls_left=3*addresses-saved,
                    sqlite_bytes=page_count*page_size, research_authorized=False)
    return progress, directories


def snapshot(path):
    with archive_snapshot(path) as db:
        progress, directories = inventory(db)
        recent = db.execute("""SELECT job,reserved,received,compressed_bytes,rows,issues FROM inventory
            ORDER BY reserved DESC LIMIT 3000""").fetchall()
    return progress, directories, [r for r in recent if r[0].split()[0] in h.KINDS]


def _pauses(day, hours=24):
    midnight = datetime.fromisoformat(f"{day}T00:00:00+00:00")
    for hour in range(hours):
        start = midnight + timedelta(hours=hour)
        if day.weekday() == 5 and hour == 14:
            yield start, start+timedelta(hours=1)
        else:
            yield start+timedelta(minutes=28), start+timedelta(minutes=42)
            if day.weekday() == 5 and hour == 13:
                yield start+timedelta(minutes=52), start+timedelta(hours=1)


def pace(records):
    """Report wall time and the portion of gaps due to scheduled pauses."""
    if not records:
        return None
    day = max(row[1][:10] for row in records)
    today = [r for r in records if r[1][:10] == day]
    start = min(datetime.fromisoformat(r[1]) for r in today)
    last = max(datetime.fromisoformat(r[2]) for r in today)
    seconds = (last-start).total_seconds()
    pauses = list(_pauses(start.date()))
    paused = 0
    previous = start
    for row in sorted(today, key=lambda r: r[1]):
        sent = datetime.fromisoformat(row[1])
        if sent > previous:
            # A group started before :28 can keep sending until :33. Its
            # inter-request spacing is work, even inside the no-start window.
            paused += sum((stop-max(begin,previous)).total_seconds()
                          for begin,stop in pauses if previous < stop <= sent)
        previous = max(previous, datetime.fromisoformat(row[2]))
    active = seconds-paused
    return dict(utc_day=day, first_reserved=start.isoformat(), last_received=last.isoformat(),
                responses=len(today), elapsed_seconds=round(seconds, 3),
                compressed_bytes=sum(row[3] for row in today),
                empty_responses=sum(row[4] == 0 for row in today),
                scheduled_idle_seconds=round(paused,3),
                saved_per_active_hour=round(len(today)*3600/active,2) if active>0 and len(today)>1 else None,
                saved_per_hour=round(len(today)*3600/seconds, 2) if seconds > 0 and len(today)>1 else None)


def recent_sizes(records):
    trios = {}
    for job, _, _, size, *_ in records:
        kind, key = job.split(" ", 1)
        trios.setdefault(key, {})[kind] = size
    return [sum(group.values()) for group in trios.values() if len(group) == len(h.KINDS)]


def etf_sizes(root):
    """Use the longest delivered price series per ETF and its matching action files."""
    best = {}
    for receipt in root.glob("*/delivery/receipt.json"):
        files = json.loads(receipt.read_bytes())["files"]
        for name, meta in files.items():
            if name.endswith("-eod.json"):
                symbol = name.removesuffix("-eod.json")
                h.require(h.SYMBOL.fullmatch(symbol), "Unexpected ETF name")
                if symbol not in best or meta["rows"] > best[symbol][0]:
                    best[symbol] = meta["rows"], receipt.parent, files
    sizes = []
    for symbol, (_, folder, files) in best.items():
        size = 0
        for kind in h.KINDS:
            name = f"{symbol}-{kind}.json"
            raw = (folder/name).read_bytes()
            h.require(h.digest(raw) == files[name]["sha256"], "ETF delivery hash mismatch")
            size += len(zlib.compress(raw, 6))
        sizes.append(size)
    return sizes


def scenario(sizes, unfinished, capacity):
    if not sizes:
        return None
    mean = statistics.mean(sizes)
    estimated = math.ceil(mean * unfinished)
    return dict(sample_trios=len(sizes), mean_bytes=round(mean, 1), median_bytes=statistics.median(sizes),
                same_mix_payload_gib=round(estimated / 2**30, 3),
                remaining_gib_before_overhead=round((capacity-estimated) / 2**30, 3))


def timeline(remaining, per_day, first, expires, saturday=None):
    days = max(0, (expires-first).days)
    saturday = per_day if saturday is None else saturday
    week = 6 * per_day + saturday
    def capacity(n):
        saturdays = (n + 6 - (5-first.weekday()) % 7) // 7
        return n*per_day - saturdays*(per_day-saturday)
    cycles = 0 if not remaining else None
    if week and remaining:
        cycles = 7*((remaining-1)//week)
        while capacity(cycles) < remaining:
            cycles += 1
    end = first + timedelta(days=cycles-1) if cycles and cycles <= days else None
    return dict(responses_per_day=per_day, saturday_responses=saturday, cycles_required=cycles,
                last_utc_day_if_within_policy=str(end) if end else None,
                calls_left_at_expiry=max(0, remaining-capacity(days)))


def plan(remaining, speed, *, first, expires, daily=worker.LIMIT, batch=worker.GROUP, slots=SLOTS, hours=HOURS):
    h.require(1 <= slots <= 200 and 1 <= batch <= 400 and 1 <= hours <= 24 and 1 <= daily <= 80000,
              "Invalid modeled limits")
    cap = min(daily, batch*slots)
    active_minutes = hours * 46
    saturday = worker.FIRST+timedelta(days=(5-worker.FIRST.weekday())%7)
    saturday_minutes = hours*60-sum((end-start)//timedelta(minutes=1) for start,end in _pauses(saturday,hours))
    days = max(0, (expires-first).days)
    forecast = dict(first_full_utc_day=str(first), exclusive_cutoff=str(expires),
                    full_days=days, requested_daily_cap=daily,
                    required_per_day=math.ceil(remaining/days) if days else None,
                    batch=batch, slots=slots, active_hours_per_day=round(active_minutes/60, 2),
                    saturday_active_hours=round(saturday_minutes/60,2),
                    at_cap=timeline(remaining, cap, first, expires), at_observed_pace=None)
    if speed and speed["responses"] >= 90 and speed["elapsed_seconds"]-speed["scheduled_idle_seconds"] >= 60:
        hourly = speed["saved_per_active_hour"]
        forecast["at_observed_pace"] = timeline(remaining, min(cap, math.floor(hourly*active_minutes/60)),
                                                first, expires, min(cap, math.floor(hourly*saturday_minutes/60)))
    return forecast


def growth(previous, current):
    """Estimate database growth only between comparable, stable catalogue readings."""
    start = datetime.fromisoformat(previous["checked_utc"])
    end = datetime.fromisoformat(current["checked_utc"])
    a, b = previous["progress"], current["progress"]
    h.require(previous["vintage"] == current["vintage"] and start < end
              and all(a[key] == b[key] for key in ("addresses", "listings", "directories_saved",
                                                   "catalogue_pending", "unsupported")),
              "Use an earlier reading of this vintage with the same catalogue")
    if "catalogue_sha256" in a:
        h.require(a["catalogue_sha256"] == b.get("catalogue_sha256"), "Directory contents changed")
    units = b["history_responses"] - a["history_responses"]
    change = b["sqlite_bytes"] - a["sqlite_bytes"]
    h.require(units >= 0 and change >= 0 and b["complete_trios"] >= a["complete_trios"],
              "Inventory or database size moved backwards")
    elapsed = (end-start).total_seconds()
    result = dict(since=start.isoformat(), catalogue_hash_compared="catalogue_sha256" in a,
                  elapsed_seconds=round(elapsed, 3), new_responses=units,
                  sqlite_growth_bytes=change, average_saved_per_hour=round(units*3600/elapsed, 2),
                  same_mix_additional_gib=None, margin_gib=None)
    # Avoid extrapolation from a single group, partial instruments or reused pages.
    if units >= 90 and change and not a["partial_trios"] and not b["partial_trios"]:
        needed = math.ceil(change * b["known_history_calls_left"] / units)
        result.update(mean_sqlite_bytes_per_trio=round(change * 3 / units, 1),
                      same_mix_additional_gib=round(needed / 2**30, 3),
                      margin_gib=round((current["storage"]["additional_archive_bytes"]-needed) / 2**30, 3))
    return result


def report(vintage, *, etf_reference=False, baseline=None, **options):
    h.require(h.ROOT.resolve() == h.ROOT, "Unexpected archive link")
    progress, directories, recent = snapshot(h.ROOT / f"{vintage}.sqlite")
    capacity = h.capacity(h.HOME)
    available = capacity["additional_archive_bytes"]
    unfinished = progress["addresses"]-progress["complete_trios"]
    history_speed = pace(recent)
    storage = dict(**capacity, additional_archive_gib=round(available/2**30, 3),
                   budget_bytes_per_unfinished_address=available//unfinished if unfinished else None,
                   recent_history=scenario(recent_sizes(recent), unfinished, available))
    if etf_reference:
        sizes = etf_sizes(h.HOME / "providers/eodhd/historical")
        storage["prior_etf_reference"] = scenario(sizes, unfinished, available)
    result = dict(vintage=str(vintage), checked_utc=h.now().isoformat(), progress=progress,
                recent_intake=h.intake_summary((row[0],row[4],row[5]) for row in recent),
                latest_directory_pace=pace(directories), recent_history_pace=history_speed,
                storage=storage, known_history_only=plan(progress["known_history_calls_left"], history_speed, **options),
                caveats=[
                    "Pending directories can add addresses. Each missing history counts once, even if deferred.",
                    "Timing assumes uninterrupted daily runs at modeled limits. No future policy is verified.",
                    "Payload estimates omit SQLite overhead. Partial addresses count as full trios. All projections assume the sampled mix.",
                    "Receipt counts include empty and flagged responses. No quality or backup approval is implied."])
    if baseline is not None:
        h.require(baseline.is_file() and not baseline.is_symlink() and baseline.stat().st_size <= 1 << 20,
                  "Expected a small, regular baseline JSON file")
        result["sqlite_growth"] = growth(json.loads(baseline.read_bytes()), result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vintage", type=date.fromisoformat)
    parser.add_argument("--etf-reference", action="store_true", help="Also compress the prior local ETF deliveries.")
    parser.add_argument("--baseline", type=Path, help="Previous JSON forecast with the same directory inventory")
    tomorrow = h.now().date()+timedelta(days=1)
    parser.add_argument("--first", type=date.fromisoformat, default=max(worker.FIRST, tomorrow))
    parser.add_argument("--expires", type=date.fromisoformat, default=worker.EXPIRES)
    parser.add_argument("--daily", type=int, default=worker.LIMIT)
    parser.add_argument("--batch", type=int, default=worker.GROUP)
    parser.add_argument("--slots", type=int, default=SLOTS)
    parser.add_argument("--hours", type=int, default=HOURS)
    print(json.dumps(report(**vars(parser.parse_args())), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as exc:
        sys.exit(f"Forecast unavailable: {exc}")
