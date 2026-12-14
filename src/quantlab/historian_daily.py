"""Resume the private worldwide vintage in bounded, independently reserved groups."""
import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta
from itertools import islice
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    collector = (root.parent if root.name == "src" else root) / "collector"
    sys.path[:0] = [str(root), str(collector/"backup"), str(collector)]
    if sys.flags.no_site:
        lib = Path(sys.executable).parents[1] / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
        sys.path.append(str(lib / "site-packages"))

from quantlab import historian as h
from quantlab import historian_resume as resume

VINTAGE = date(2026, 12, 13)
FIRST = date(2026, 12, 15)
EXPIRES = date(2027, 1, 10)
LIMIT = 54000
GROUP = 300
DONE = {"quota_stop", "run_limit", "eligible_queue_finished", "provider_stop", "stopped"}
# One first-window cohort for comparing coverage across three new venues.
# Each address must still match the archived active directory before dispatch.
VENUE_SAMPLE = (
    ("LSE", "VUSA", "IE00B3XXRP09"), ("LSE", "VWRL", "IE00B3RBWM25"), ("LSE", "SHEL", "GB00BP6MXD84"),
    ("TO", "XIU", "CA46428D1087"), ("TO", "XIC", "CA46430J1012"), ("TO", "RY", "CA7800871021"),
    ("XETRA", "EUNL", "IE00B4L5Y983"), ("XETRA", "EXS1", "DE0005933931"), ("XETRA", "SAP", "DE0007164600"),
)
SSH = (*h._SSH[:1], "-oServerAliveInterval=20", "-oServerAliveCountMax=4", *h._SSH[1:-3],
       "/usr/bin/nc", "-N", "-w", "425", "-U", "/run/quantlab-historian.sock")


def exchange(payload):
    result = subprocess.run(SSH, input=json.dumps(payload).encode()+b"\n",
                            check=True, capture_output=True, timeout=450)
    header, sep, raw = result.stdout.partition(b"\n")
    h.require(sep and len(header) <= 2048 and len(raw) <= 96 << 20, "Invalid daily Pi frame")
    return h._json(header), raw


def probe(day):
    info, body = exchange("probe")
    h.require(not body and info == dict(status="ready", first=str(FIRST), expires=str(EXPIRES),
                                       limit=LIMIT, group=GROUP, day=str(day)), "Check daily Pi configuration")
    return info


def window(clock):
    if not FIRST <= clock.date() < EXPIRES or clock.hour >= 20 or resume.backup_break(clock):
        return False
    # The Saturday collector starts at 09:00 Eastern during this winter term.
    return not (clock.weekday() == 5 and (clock.hour == 13 and clock.minute >= 52 or clock.hour == 14))


def audit(progress):
    import audit_world
    result = audit_world.reconcile(prior=progress.get("verified"))
    progress["verified"] = {key: value["verified_prefix"] for key,value in result["archives"].items()}
    return result["archives"][str(VINTAGE)]["responses"]


def pilot(db):
    first = [r[0] for r in db.execute(
        "SELECT job FROM responses WHERE job GLOB 'eod *' OR job GLOB 'div *' OR job GLOB 'splits *' "
        "ORDER BY reserved LIMIT 3")]
    if not first:
        return False
    h.require(first[0].startswith("eod US ") and resume.pilot_ok(db, first),
              "First US pilot is incomplete or needs review")
    return True


def initial(day):
    start = datetime.combine(day, time.min, UTC)
    deferred = {}
    verified = {}
    for path in sorted(resume.BASE.glob("????-??-??.json")):
        if str(VINTAGE) < path.stem < str(day):
            prior = h._json(path.read_bytes())
            h.require(prior["vintage"] == str(VINTAGE), "Unexpected archive vintage")
            deferred.update(prior["deferred"])
            verified = prior.get("verified", verified)
    return dict(vintage=str(VINTAGE), starts=start.isoformat(), ends=(start+timedelta(hours=20)).isoformat(),
                deferred=deferred, verified=verified, requested=0, histories=0, directories=0, group=GROUP, refusals=0)


def sample_jobs(db, day, progress):
    if day != FIRST or not progress["pilot_verified"]:
        return ()
    pending_sample = []
    for market, code, isin in VENUE_SAMPLE:
        identity = db.execute("""
            SELECT population,venue,isin,supported FROM listings WHERE market=? AND code=?
        """, [market, code]).fetchall()
        if identity != [("active", market, isin, 1)]:
            continue
        for kind in h.KINDS:
            job = f"{kind} {market} {code}"
            if job not in progress["deferred"] and not db.execute(
                    "SELECT 1 FROM responses WHERE job=?", [job]).fetchone():
                pending_sample.append(job)
    return tuple(pending_sample)


def pending(db, progress, sample=()):
    priority = set(sample)
    inserted = False
    for job in h.jobs(db):
        kind, market, *_ = job.split()
        if market == "MONEY" or job in progress["deferred"]:
            continue
        if not inserted and kind in h.KINDS:
            yield from sample
            inserted = True
        if job not in priority:
            yield job


def download(db, day, progress, log):
    sample = sample_jobs(db, day, progress)
    priority = set(sample)
    queue = pending(db, progress, sample)
    for job in queue:
        left = LIMIT - progress["requested"]
        if left <= 0:
            return "run_limit"
        history = job.split()[0] in h.KINDS
        group = [job]
        is_pilot = history and not progress["pilot_verified"]
        if history:
            n = min(left, 3 if is_pilot else progress["group"])
            if job in priority:
                n = min(n, len(priority))
            group.extend(islice(queue, n-1))
            priority.difference_update(group)
            if is_pilot:
                h.require(len(group) == 3 and job.startswith("eod US "), "Expected a complete US pilot")
        clock = h.now()
        if clock.date() != day or not window(clock):
            return "paused"
        resume.ensure_ready(clock)
        clock = h.now()
        if clock.date() != day or not window(clock):
            return "paused"
        progress.update(current=job, in_flight=group, requested=progress["requested"]+len(group))
        log("downloading")
        reply, raw = exchange(dict(day=str(day), jobs=group if len(group)>1 else job))
        status = reply["status"]
        if status == "budget":
            progress.pop("in_flight")
            return "quota_stop"
        h.space(h.HOME)
        saved = 0
        if len(group) > 1:
            try:
                info = h.receive_group(db, group, reply=(reply, raw))
                saved = len(group)
            except h.IncompleteGroup as exc:
                if status not in ("http", "stop"):
                    raise
                saved = exc.completed
        elif status == "ok":
            h.save(db, job, reply, raw)
            info = reply
            saved = 1
        else:
            h.require(not raw and status in ("http", "stop"), "Unexpected response")
        progress["histories" if history else "directories"] += saved
        progress.pop("in_flight")
        if is_pilot:
            h.require(saved == 3 and resume.pilot_ok(db, group), "First US pilot needs review")
            progress["pilot_verified"] = True
        if saved < len(group):
            # Rebuild the queue to recover every unattempted member of the tail.
            failed = group[saved]
            progress["current"] = failed
            if status == "http" and (reply["code"] == 404 or not history and reply["code"] == 403):
                progress["deferred"][failed] = reply["code"]
                progress["refusals"] += 1
                if progress["refusals"] >= 5:
                    return "provider_stop"
            elif status == "stop" and reply.get("reason") == "time or size" and saved:
                progress["group"] = min(progress["group"], max(3, saved * 4 // 5))
            else:
                progress["reason"] = f"HTTP {reply['code']}" if status == "http" else "Provider or transport stop"
                return "provider_stop"
            return "paused"
        progress.pop("current", None)
        log("saved")
        if info["available_before"] <= 1:
            return "quota_stop"
    return "eligible_queue_finished"


def recover(db, progress):
    """Reconcile an interrupted dispatch independently of later probe/backup status."""
    count = db.execute("SELECT count(*) FROM responses").fetchone()[0]
    expected = progress["baseline"] + progress["directories"] + progress["histories"]
    group = progress.get("in_flight", [])
    extra = count - expected
    h.require(0 <= extra <= len(group), "Unexpected inventory change")
    if not group:
        return
    if not extra:
        progress["reason"] = "Delivery uncertain after dispatch. No same-day replay."
        return "provider_stop"
    tail = db.execute("SELECT job FROM responses ORDER BY rowid DESC LIMIT ?", (extra,))
    h.require([row[0] for row in tail] == group[:extra][::-1], "Unexpected inventory change")
    key = "histories" if group[0].split()[0] in h.KINDS else "directories"
    progress[key] += extra
    progress.pop("in_flight")
    progress.pop("baseline")
    progress["restore_count"] = count
    if extra < len(group):
        progress["reason"] = "Partial delivery after interruption. No same-day replay of uncertain tail."
        return "provider_stop"
    return "awaiting_restore"


def run():
    clock = h.now()
    if not window(clock):
        return "outside_window"
    day = clock.date()
    base = resume.BASE
    h.require(base.resolve() == base and not base.stat().st_mode & 0o077, "Check private resume folder")
    with (base / "daily.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = base / f"{day}.json"
        if (base / "daily.finished").exists():
            return "eligible_queue_finished"
        progress = h._json(path.read_bytes()) if path.exists() else initial(day)
        if progress.get("state") in DONE:
            return progress["state"]

        def log(state):
            resume.checkpoint(day, progress, state)

        try:
            resume.ensure_ready(clock)
            if "baseline" not in progress:
                log("auditing")
                restored = audit(progress)
                h.require(restored == progress.get("restore_count", restored), "Unexpected restored inventory")
                progress.pop("restore_count", None)
                progress["baseline"] = restored - progress["directories"] - progress["histories"]
                log("audited")
            if not window(h.now()) or h.now().date() != day:
                return "paused"
            probe(day)
            with resume.archive(h.ROOT/f"{VINTAGE}.sqlite", True) as db:
                recovery = recover(db, progress)
                if recovery:
                    log(recovery)
                    return recovery
                progress["pilot_verified"] = pilot(db)
                progress.pop("error", None)
                state = download(db, day, progress, log)
            log(state)
            if state == "eligible_queue_finished":
                (base / "daily.finished").touch(mode=0o600, exist_ok=False)
            return state
        except (subprocess.SubprocessError, BlockingIOError) as exc:
            progress["error"] = type(exc).__name__
            if progress.get("in_flight") and isinstance(exc, subprocess.SubprocessError):
                progress["reason"] = "Delivery uncertain after dispatch. No same-day replay."
                log("provider_stop")
            else:
                log("unavailable")
            raise
        except Exception as exc:
            progress["error"] = str(exc)[:200] if isinstance(exc, ValueError) else type(exc).__name__
            # Before opening the writer there is nothing to replay. Retry a
            # pending backup or audit at the next scheduled wake.
            log("waiting" if "baseline" not in progress or "backup" in str(exc).lower() else "stopped")
            raise


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--probe", action="store_true", help="Check the Pi, storage and restored ledger without downloading")
    mode.add_argument("--offline", action="store_true", help="Check installed imports and restored ledger locally")
    args = parser.parse_args()
    if args.offline:
        resume.ensure_ready(h.now())
        print(json.dumps(dict(verified_responses=audit({}), first=str(FIRST), expires=str(EXPIRES))))
    elif args.probe:
        resume.ensure_ready(h.now())
        print(json.dumps(dict(pi=probe(h.now().date()), verified_responses=audit({}), ssh=SSH[-1])))
    else:
        print(run())
