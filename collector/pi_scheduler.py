"""One Pi-owned dispatch. No token handling, fallback downloader or implicit takeover."""
import fcntl
import hashlib
import json
import re
from datetime import timedelta

import historian_daily as daily
import historian_request as worker
import pi_stage
import pi_vault


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(record):
    return digest(json.dumps(record, sort_keys=True, separators=(",", ":")).encode())


def window(now):
    if (not daily.FIRST <= now.date() < daily.EXPIRES or now.utcoffset() != timedelta()
            or now.hour >= 20 or 28 <= now.minute < 42
            or now.weekday() == 5 and (now.hour == 14 or now.hour == 13 and now.minute >= 52)):
        return None
    hour = now.replace(minute=0, second=0, microsecond=0)
    stop = min(hour + timedelta(minutes=33 if now.minute < 28 else 93), hour.replace(hour=20))
    if now.weekday() == 5 and now.hour == 13:
        stop = min(stop, hour.replace(hour=13, minute=58))
    return now, stop


def validate(plan):
    if (set(plan) != {"vintage", "prefix", "prefix_sha256", "jobs"}
            or plan["vintage"] != "2026-12-13" or type(plan["prefix"]) is not int
            or plan["prefix"] <= 0 or not re.fullmatch("[a-f0-9]{64}", plan["prefix_sha256"])):
        raise ValueError("Unverified queue base")
    jobs = plan["jobs"]
    if (not isinstance(jobs, list) or not 2 <= len(jobs) <= daily.LIMIT
            or len(jobs) != len(set(jobs))):
        raise ValueError("Invalid queue size or duplicate")
    for job in jobs:
        worker.route(job)
        kind, market, _ = job.split(" ")
        if kind not in worker.c.ENDPOINTS or market == "MONEY":
            raise ValueError("Deferred market or directory")
    return identity(plan)


def ready(evidence, epoch, now):
    # Trusted verifier output only. The Mac must still pass both existing
    # backup gates and the space check, even while the Pi has ample disk.
    due = now.replace(minute=35, second=0, microsecond=0)
    if due > now:
        due -= timedelta(hours=1)
    if (evidence["epoch"] != epoch or evidence["ready"] is not True
            or not due <= evidence["checked"] <= now
            or not all(due <= evidence[name] <= evidence["checked"] for name in ("research", "collector"))):
        raise ValueError("Stale or mismatched readiness proof")


def verify_restore(proof, sealed, vault):
    sha = digest(sealed.read_bytes())
    if (proof.get("restored") is not True or proof.get("verified") is not True or proof.get("rehearsal")
            or proof.get("filename") != sealed.name
            or proof["repository_id"] != vault["repository_id"] or proof["sha256"] != sha
            or not re.fullmatch("[a-f0-9]{64}", proof["snapshot"])
            or proof["bytes"] != sealed.stat().st_size):
        raise ValueError("Missing independent restore proof")
    return sha


def tick(root, spool, cert, plan, *, gate, vault, restore_bytes):
    """Serialize from preflight through independent restore. Ledger owns the cursor."""
    if not window(worker.c.now()):
        return "outside_window"
    epoch = validate(plan)
    offset = worker.cursor_pi(root, epoch=epoch)
    if type(offset) is not int or not 0 <= offset <= len(plan["jobs"]):
        raise ValueError("Invalid cursor")
    if offset == len(plan["jobs"]):
        return "complete"
    jobs = plan["jobs"][offset:offset + daily.GROUP]
    if len(plan["jobs"]) - offset == daily.GROUP + 1:
        jobs.pop()
    if len(jobs) < 2:
        raise ValueError("Replan the final single job on the Mac")
    with (root / ".pi-scheduler.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pi_stage.preflight(spool, restore_bytes=restore_bytes)
        pi_stage.private(cert, public=True)
        pi_vault.workspace(spool)
        pi_vault.preflight(**vault)
        evidence = gate(epoch)
        now = worker.c.now()
        bounds = window(now)
        if not bounds:
            return "outside_window"
        ready(evidence, epoch, now)
        # Test the exact encryption path and recheck capacity after remote I/O.
        pi_stage.encrypt(cert, b"QuantLab offline encryption check")
        pi_stage.preflight(spool, restore_bytes=restore_bytes)
        bounds = window(worker.c.now())
        if not bounds:
            return "outside_window"
        ready(evidence, epoch, bounds[0])
        batch = identity(dict(epoch=epoch, offset=offset, jobs=jobs))
        info, raw = worker.handle_pi(root, jobs, window=bounds, epoch=epoch)
        if not raw:
            return "stopped"
        # Keep partial bytes as evidence, never clear an uncertain dispatch.
        sealed = pi_stage.stage(spool, batch, worker.h._frame(info, raw), cert, restore_bytes=restore_bytes)
        sha = digest(sealed.read_bytes())
        proof = pi_vault.protect(sealed, expected_sha256=sha, **vault)
        verify_restore(proof, sealed, vault)
        if info != {"status": "group", "count": len(jobs)}:
            return "reconcile_partial"
        worker.ack_pi(root, jobs, epoch=epoch, snapshot=proof["snapshot"], sha256=sha)
        return "restored"
