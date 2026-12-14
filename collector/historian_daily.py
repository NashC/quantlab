"""Serve one bounded request from the private Mac collector over a Unix socket."""
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import historian_request as worker
from historian_request import c, h

FIRST = date(2026, 12, 15)
EXPIRES = date(2027, 1, 10)
LIMIT = 54000
GROUP = 300


def serve(root, source, output):
    line = source.readline(40000)
    if not line.endswith(b"\n") or len(line) >= 40000:
        raise c.Reject("Invalid frame")
    request = json.loads(line, object_pairs_hook=c._unique_keys)
    clock = c.now()
    day = clock.date()
    if request == "probe":
        with c.account(root) as quota:
            h.daily.check_activation(root, clock.astimezone(c.NY).date())
            policy = quota.subscription
            if not c._active(policy, day) or policy.get("max_batch", 1) < GROUP:
                raise c.Reject("Check paid policy")
            info = dict(status="ready", first=str(FIRST), expires=min(policy["expires"], str(EXPIRES)),
                        limit=LIMIT, group=GROUP, day=str(day))
        data = b""
    else:
        if (not FIRST <= day < EXPIRES or request["day"] != str(day) or clock.hour >= 20
                or 28 <= clock.minute < 42
                or day.weekday() == 5 and clock.hour == 14 and clock.minute < 28):
            raise c.Reject("Outside the daily schedule")
        jobs = request["jobs"]
        if isinstance(jobs, str):
            if jobs.split(" ")[0] not in ("active", "delisted", *c.ENDPOINTS):
                raise c.Reject("Invalid individual job")
            names = [jobs]
        elif isinstance(jobs, list) and 2 <= len(jobs) <= GROUP:
            names = jobs
        else:
            raise c.Reject("Invalid group")
        for name in names:
            worker.route(name)
            if name.split(" ")[1] == "MONEY":
                raise c.Reject("Market deferred")
        # A queued worker cannot spend after its start window. Finish the last
        # response before :35, and release the account for Saturday's weekly run.
        hour = clock.replace(minute=0, second=0, microsecond=0)
        stop = hour + timedelta(minutes=33 if clock.minute < 28 else 93)
        stop = min(stop, hour.replace(hour=20))
        if day.weekday() == 5 and clock.hour == 13:
            stop = min(stop, hour.replace(hour=14) - timedelta(minutes=2))
        info, data = worker.handle(root, jobs, window=(clock, stop), daily_limit=LIMIT)
    output.write(h._frame(info, data))


if __name__ == "__main__":
    try:
        serve(Path(os.environ["STATE_DIRECTORY"]), sys.stdin.buffer, sys.stdout.buffer)
    except Exception:
        sys.exit("Historian daily request rejected. Check window, subscription, queue and ledger.")
