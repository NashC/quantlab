"""One paid Historian reservation. Charge a single request or a bounded ordered group."""
import http.client
import json
import os
import re
import sys
import time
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


def handle(root, job, *, window=None, daily_limit=None):
    grouped = isinstance(job, list)
    jobs = job if grouped else [job]
    if grouped and (not 2 <= len(jobs) <= c.MAX_HISTORIAN_BATCH or len(set(jobs)) != len(jobs)
                    or any(j.split(" ")[0] not in c.ENDPOINTS for j in jobs)):
        raise c.Reject("Invalid request group")
    routes = [route(j) for j in jobs]
    deadline = time.monotonic() + (300 if daily_limit is not None else 165)
    with c.account(root) as quota:
        clock = c.now()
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
        batch = dict(units=len(jobs), jobs_sha256=c.sha(json.dumps(jobs).encode())) if grouped else None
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
