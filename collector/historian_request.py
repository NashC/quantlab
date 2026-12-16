"""One paid Historian reservation. Charge a single request or a bounded ordered group."""
import http.client
import json
import os
import re
import sqlite3
import stat
import sys
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect as c
import history_request as h

LIMIT = 32 << 20


def route(job):
    if job == "exchanges":
        return "exchanges-list/", {}
    parts = job.split(" ")
    if len(parts) not in (2, 3) or not re.fullmatch("[A-Z0-9_-]{1,16}", parts[1]):
        raise c.Reject("Invalid exchange")
    kind, exchange = parts[:2]
    if len(parts) == 2 and kind in ("active", "delisted"):
        return "exchange-symbol-list/" + exchange, {"delisted": "1"} if kind == "delisted" else {}
    if (len(parts) != 3 or kind not in c.ENDPOINTS
            or not re.fullmatch(r"[A-Za-z0-9^][A-Za-z0-9.^_+~&-]{0,79}", parts[2])):
        raise c.Reject("Invalid historical job")
    return kind + "/" + quote(parts[2], safe="") + "." + exchange, {}


def get(path, params, token, limit):
    query = urlencode(dict(params, fmt="json", api_token=token))
    conn = http.client.HTTPSConnection("eodhd.com", timeout=45)
    try:
        conn.request("GET", "/api/" + path + "?" + query, headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return response.status, response.getheader("Retry-After"), b""
        raw = response.read(limit + 1)
        if len(raw) > limit or token in raw:
            raise c.Reject("Unsafe response")
        return 200, None, raw
    finally:
        conn.close()


def allowance(profile, day):
    # Never include purchased extras. Leave headroom for the scheduled collector.
    def count(k):
        if not re.fullmatch(r"[0-9]{1,9}", str(profile[k])):
            raise c.Reject("Unknown account usage")
        return int(profile[k])
    used = count("apiRequests")
    date = datetime.strptime(profile["apiRequestsDate"], "%Y-%m-%d").date()
    if date > day or count("dailyRateLimit") < 100000:
        raise c.Reject("Unconfirmed paid quota")
    return 100000 - (used if date == day else 0)


class TransportFailure(c.Reject):
    """Paid request may have reached the provider."""


def fetch(quota, path, params, token):
    try:
        status, retry, data = get(path, params, token, LIMIT)
    except (OSError, http.client.HTTPException):
        quota.defer(10)
        raise TransportFailure("Transport failed") from None
    if status == 429 or 500 <= status < 600:
        try:
            quota.defer(c.backoff(retry, 0))
        except c.Reject:
            quota.defer(60)
            raise
    if status == 200 and not data.lstrip().startswith(b"["):
        raise c.Reject("Expected an array")
    return status, data


# An administrator pins the evidence after the Mac is drained. This is not
# part of the socket protocol. Either half alone fences both callers.
HANDOFF = Path("/opt/quantlab-collector/pi-handoff.json")
OWNER = ".historian-owner.sqlite"


def _approved():
    meta = HANDOFF.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & 0o022:
        raise c.Reject("Unsafe ownership pin")
    return json.loads(HANDOFF.read_bytes(), object_pairs_hook=c._unique_keys)


def _sha(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _epoch(plan):
    return c.sha(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode())


def _validate(plan, evidence):
    if (set(plan) != {"prefix", "prefix_sha256", "vintage", "jobs"}
            or plan["vintage"] != "2026-12-13" or type(plan["prefix"]) is not int
            or plan["prefix"] <= 0 or not _sha(plan["prefix_sha256"])
            or evidence["restored_prefix"] != plan["prefix"]
            or evidence["restored_sha256"] != plan["prefix_sha256"]
            or evidence["epoch"] != _epoch(plan)
            or not all(_sha(evidence[key]) for key in ("idle_sha256", "vault_sha256"))
            or not isinstance(evidence["day"], str)
            or not re.fullmatch(r"2026-12-(?:1[5-9]|2[0-9]|3[01])|2027-01-0[1-9]", evidence["day"])):
        raise c.Reject("Unverified handoff")


def _ledger_batches(root, day):
    # One fresh UTC day per handoff. Scheduled single-call reservations
    # coexist, but a previous worldwide run must never be silently replayed.
    paths = sorted((root / "calls").glob(day+"-*"), key=c.call_order)
    return [entry["batch"] for path in paths if "batch" in (entry := c.read(path))]


def prepare_pi(root, plan, *, evidence):
    """Arm exactly one ordered queue under the same lock as every paid call."""
    _validate(plan, evidence)
    jobs = plan["jobs"]
    if not isinstance(jobs, list) or not 2 <= len(jobs) <= 54000 or len(set(jobs)) != len(jobs):
        raise c.Reject("Invalid handoff queue")
    for job in jobs:
        route(job)
        if job.split()[0] not in c.ENDPOINTS or job.split()[1] == "MONEY":
            raise c.Reject("Invalid handoff job")
    with c.account(root):
        if _approved() != evidence:
            raise c.Reject("Missing operator approval")
        if _ledger_batches(root, evidence["day"]):
            raise c.Reject("Expected a fresh worldwide UTC day")
        path = root / OWNER
        with path.open("xb"):
            pass
        c.sync_directory(root)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE handoff(plan TEXT, evidence TEXT, position INTEGER)")
            db.execute("CREATE TABLE attempts(position INTEGER, units INTEGER CHECK(units BETWEEN 2 AND 300))")
            db.execute("CREATE TABLE intents(position INTEGER PRIMARY KEY, jobs TEXT, complete INTEGER DEFAULT 0, snapshot TEXT UNIQUE, digest TEXT UNIQUE)")
            db.execute("INSERT INTO handoff VALUES (?,?,0)", (json.dumps(plan), json.dumps(evidence)))
    return evidence["epoch"]


def cursor_pi(root, *, epoch):
    with c.account(root):
        return _guard(root, None, epoch)


def _guard(root, jobs, epoch, *, attempt=False, record=False, complete=False, receipt=None):
    # Caller holds c.account(). Refuse to recreate or reset a lost guard.
    path = root / OWNER
    if not path.is_file() or path.is_symlink():
        raise c.Reject("Missing ownership state")
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        raw, proof, position = db.execute("SELECT * FROM handoff").fetchone()
        plan, evidence = json.loads(raw), json.loads(proof)
        _validate(plan, evidence)
        if (_approved() != evidence or evidence["epoch"] != epoch
                or (evidence["day"] != str(c.now().date()) and receipt is None and not complete)
                or not 0 <= position <= len(plan["jobs"])):
            raise c.Reject("Ownership, day, or cursor mismatch")
        pending = db.execute("SELECT jobs, complete FROM intents WHERE position=? AND digest IS NULL",
                             (position,)).fetchone()
        if not pending:
            # Detect a restored or lost cursor independently of the SQLite
            # journal, before contacting even the provider usage endpoint.
            expected = []
            offset = 0
            for start, raw_jobs, digest in db.execute("SELECT position,jobs,digest FROM intents ORDER BY position"):
                batch = json.loads(raw_jobs)
                if start != offset or not digest or plan["jobs"][offset:offset+len(batch)] != batch:
                    raise c.Reject("Noncontiguous delivery evidence")
                expected.append(dict(units=len(batch), jobs_sha256=c.sha(raw_jobs.encode())))
                offset += len(batch)
            if position != offset or expected != _ledger_batches(root, evidence["day"]):
                raise c.Reject("Ownership ledger mismatch")
        if jobs is None:
            if pending:
                raise c.Reject("Reconcile pending delivery before continuing")
            return position
        if (not isinstance(jobs, list) or not 2 <= len(jobs) <= 300
                or plan["jobs"][position:position+len(jobs)] != jobs):
            raise c.Reject("Ownership, day, or queue mismatch")
        if attempt:
            # Keep the Mac requested-unit ceiling even when the free usage
            # endpoint fails before a reservation. No provider charge inferred.
            used, = db.execute("SELECT coalesce(sum(units), 0) FROM attempts").fetchone()
            if pending or used < position or used + len(jobs) > 54000:
                raise c.Reject("Pending delivery or Pi requested-unit limit")
            db.execute("INSERT INTO attempts VALUES (?,?)", (position, len(jobs)))
            return
        if complete:
            if not pending or json.loads(pending[0]) != jobs or pending[1]:
                raise c.Reject("Invalid dispatch completion")
            db.execute("UPDATE intents SET complete=1 WHERE position=?", (position,))
        elif receipt is None:
            if pending:
                raise c.Reject("Reconcile pending delivery before continuing")
            if record:
                db.execute("INSERT INTO intents(position,jobs) VALUES (?,?)", (position,json.dumps(jobs)))
        else:
            if not pending or not pending[1] or json.loads(pending[0]) != jobs or not all(map(_sha, receipt)):
                raise c.Reject("Missing verified delivery")
            db.execute("UPDATE intents SET snapshot=?,digest=? WHERE position=?", (*receipt,position))
            db.execute("UPDATE handoff SET position=?", (position+len(jobs),))


def ack_pi(root, jobs, *, epoch, snapshot, sha256):
    """Trusted scheduler calls only after complete staging and independent restore."""
    with c.account(root):
        _guard(root, jobs, epoch, receipt=(snapshot, sha256))


def handle_pi(root, job, *, window, epoch):
    """Local scheduler entry only. No socket parameter selects the Pi role."""
    if (not _sha(epoch) or not isinstance(job, list) or not window
            or len(window) != 2 or window[0].utcoffset() != timedelta()
            or window[1].utcoffset() != timedelta()):
        raise c.Reject("Invalid Pi request")
    return handle(root, job, window=window, daily_limit=54000, _epoch_pin=epoch)


def handle(root, job, *, window=None, daily_limit=None, _epoch_pin=None):
    grouped = isinstance(job, list)
    jobs = job if grouped else [job]
    if grouped and (not 2 <= len(jobs) <= c.MAX_HISTORIAN_BATCH or len(set(jobs)) != len(jobs)
                    or any(j.split(" ")[0] not in c.ENDPOINTS for j in jobs)):
        raise c.Reject("Invalid request group")
    routes = [route(j) for j in jobs]
    deadline = time.monotonic() + (300 if daily_limit is not None else 165)
    with c.account(root) as quota:
        clock = c.now()
        if _epoch_pin is None:
            if os.path.lexists(root / OWNER) or os.path.lexists(HANDOFF):
                raise c.Reject("Mac Historian fenced for handoff")
        else:
            if (clock.hour >= 20 or 28 <= clock.minute < 42
                    or clock.weekday() == 5 and (clock.hour == 14 or clock.hour == 13 and clock.minute >= 52)):
                raise c.Reject("Outside Pi start window")
            _guard(root, jobs, _epoch_pin)
        if window and not window[0] <= clock < window[1]:
            raise c.Reject("Outside the authorized run")
        h.daily.check_activation(root, clock.astimezone(c.NY).date())
        budget = h.budget(root, quota, clock)
        if not budget["subscription"] or not budget["available"]:
            return dict(status="budget", **budget), b""
        if len(jobs) > budget["subscription"].get("max_batch", 1):
            raise c.Reject("Grouped collection disabled or limit exceeded")
        status = quota.status()
        if (len(jobs) > status["remaining_units"] - budget["protected"]
                or daily_limit is not None and status["reserved_units"] + len(jobs) > daily_limit):
            return dict(status="budget", **budget), b""
        cutoff = datetime.combine(clock.date()+c.DAY, datetime.min.time(), UTC) - timedelta(seconds=120)
        if window:
            cutoff = min(cutoff, window[1])
        quota.preflight(1, cutoff)
        if _epoch_pin is not None:
            _guard(root, jobs, _epoch_pin, attempt=True)
        token = c.token()
        # /user is free. Only return the numerical headroom, never the account record.
        try:
            status, _, body = get("user", {}, token, 65536)
        except (OSError, http.client.HTTPException):
            # Only this free lookup can prove we never reached reserve().
            if daily_limit is not None:
                return dict(status="unreserved", reason="usage_lookup_transport"), b""
            raise
        if status != 200:
            raise c.Reject("Cannot confirm paid usage")
        left = allowance(json.loads(body, object_pairs_hook=c._unique_keys), clock.date())
        if left - len(jobs) < max(200, budget["protected"]) or c.now().date() != clock.date():
            raise c.Reject("Insufficient paid headroom")
        if _epoch_pin is not None:
            # /user and lock contention can take us into the protected break.
            current = c.now()
            if (current >= cutoff or 28 <= current.minute < 42
                    or current.weekday() == 5 and (current.hour == 14 or current.hour == 13 and current.minute >= 52)):
                raise c.Reject("Pi start window elapsed before reservation")
        batch = dict(units=len(jobs), jobs_sha256=c.sha(json.dumps(jobs).encode())) if grouped else None
        if _epoch_pin is not None:
            # Persist before reserve. Any crash or partial delivery leaves
            # an unresolved intent, even if no ledger record survived.
            _guard(root, jobs, _epoch_pin, record=True)
        stamp = quota.reserve(cutoff=cutoff, not_before=clock, batch=batch)
        output = bytearray()
        previous = stamp
        for i, (path, params) in enumerate(routes):
            if i:
                time.sleep(0.15)  # Under 401 paid requests/minute even with instantaneous replies.
            sent = c.now() if grouped else stamp
            if sent < previous or sent >= cutoff or time.monotonic() >= deadline or len(output) >= 64 << 20:
                return dict(status="stop", reason="time or size"), output
            try:
                status, data = fetch(quota, path, params, token)
            except c.Reject as exc:
                if daily_limit is not None:
                    reason = "transport" if isinstance(exc, TransportFailure) else "response rejected"
                    return dict(status="stop", reason=reason), output
                if output:
                    return dict(status="stop", reason="provider or transport"), output
                raise
            received = c.now()
            if received < sent or received.date() != stamp.date():
                raise c.Reject("Response clock changed")
            if status != 200:
                return dict(status="http", code=status), output
            info = dict(status="ok", job=jobs[i], reserved=sent.isoformat(), received=received.isoformat(),
                        sha256=c.sha(data), available_before=budget["available"], provider_before=left)
            if not grouped:
                return info, data
            info.update(slot=stamp.isoformat(), length=len(data))
            output.extend(h._frame(info,data))
            previous = received
        if _epoch_pin is not None:
            _guard(root, jobs, _epoch_pin, complete=True)
        return dict(status="group", count=len(jobs)), output


if __name__ == "__main__":
    try:
        line = sys.stdin.buffer.readline(50000)
        if len(line) >= 50000 or not line.endswith(b"\n"):
            raise c.Reject("Invalid input")
        job = line[:-1].decode("ascii")
        if job.startswith("["):
            job = json.loads(job)
        info, body = handle(Path(os.environ["STATE_DIRECTORY"]), job)
        sys.stdout.buffer.write(h._frame(info, body))
    except Exception:
        sys.exit("Historian request stopped. Check paid entitlement, ledger and transport.")
