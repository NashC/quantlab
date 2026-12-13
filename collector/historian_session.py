"""Run one bounded Historian session on the original authenticated SSH pipe."""
import json
import os
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import historian_request as worker
from historian_request import c, h

MAX_REQUESTS = 9000
MAX_GROUP = 90


def window(day):
    start = datetime.combine(day, time.min, UTC)
    return start, start + timedelta(hours=3, minutes=28)


def preflight(root, day):
    start, end = window(day)
    clock = c.now()
    if not start - timedelta(hours=1, minutes=20) <= clock < end:
        raise c.Reject("Wrong session date")
    with c.account(root) as quota:
        h.daily.check_activation(root, clock.astimezone(c.NY).date())
        policy = quota.subscription
        if not c._active(policy, day) or policy.get("max_batch", 1) < MAX_GROUP:
            raise c.Reject("No applicable paid term")
        return dict(status="ready", day=str(day), limit=MAX_REQUESTS, expires=end.isoformat())


def emit(output, meta, body=b""):
    output.write(h._frame(dict(meta, bytes=len(body)), body))
    output.flush()


def serve(root, day, source, output):
    emit(output, preflight(root, day))
    bounds = window(day)
    remaining = MAX_REQUESTS
    while remaining:
        line = source.readline(15000)
        if not line:
            return
        if len(line) >= 15000 or not line.endswith(b"\n"):
            raise c.Reject("Invalid frame")
        job = json.loads(line)
        if job == "ping":
            emit(output, preflight(root, day))
            continue
        if not bounds[0] <= c.now() < bounds[1]:
            raise c.Reject("Wrong run window")
        if isinstance(job, str):
            if job.split(" ")[0] not in ("active", "delisted") or job.endswith(" MONEY"):
                raise c.Reject("Only pending directories are allowed singly")
            units = 1
        elif isinstance(job, list) and 2 <= len(job) <= MAX_GROUP:
            if any(not isinstance(j, str) or j.split(" ")[1:2] != ["US"] for j in job):
                raise c.Reject("This run is limited to US histories")
            units = len(job)
        else:
            raise c.Reject("Invalid request group")
        if units > remaining:
            raise c.Reject("Session request budget exhausted")
        remaining -= units
        info, data = worker.handle(root, job, window=bounds)
        emit(output, info, data)
        if info["status"] not in ("ok", "group") and not (
                units == 1 and info["status"] == "http" and info.get("code") in (403, 404)):
            return


if __name__ == "__main__":
    try:
        serve(Path(os.environ["STATE_DIRECTORY"]), date.fromisoformat(sys.argv[1]),
              sys.stdin.buffer, sys.stdout.buffer)
    except Exception:
        sys.exit("Historian session closed. Check time, paid allowance and ledger.")
