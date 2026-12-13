"""Arm one UTC rollover over an already authenticated pipe, with hourly backup breaks."""
import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile

if __name__ == "__main__":
    # The standalone LaunchAgent uses a private copy of this package.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if sys.flags.no_site:
        # Load the installed dependencies without the editable checkout's .pth file.
        deps = Path(sys.executable).parents[1] / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
        sys.path.append(str(deps / "site-packages"))

from quantlab import historian as h

BASE = Path.home() / "Library/Application Support/QuantLab/HistorianResume"
MAX_REQUESTS = 9000
MAX_GROUP = 90


def timeout(_signal, _frame):
    raise TimeoutError("Pi session did not respond")


class Session:
    def __init__(self, day):
        self.day = day
        self.command = (*h._SSH[:1], "-oServerAliveInterval=20", "-oServerAliveCountMax=4",
                        *h._SSH[1:-1], "/opt/quantlab-collector/run-historian-session.sh", str(day))

    def __enter__(self):
        self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            self.ready(None)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *args):
        try:
            self.process.stdin.close()
            self.process.stdout.close()
            self.process.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait()

    def ready(self, message="ping"):
        info, body = self.exchange(message)
        h.require(info["status"] == "ready" and info["day"] == str(self.day)
                  and info["limit"] == MAX_REQUESTS and not body, "Wrong Pi session")

    def exchange(self, job):
        prior = signal.signal(signal.SIGALRM, timeout)
        signal.alarm(245 if isinstance(job, list) else 135)
        try:
            if job is not None:
                self.process.stdin.write(json.dumps(job).encode()+b"\n")
                self.process.stdin.flush()
            header = self.process.stdout.readline(2048)
            h.require(header.endswith(b"\n"), "Pi session closed or invalid response header")
            meta = h._json(header)
            size = meta.pop("bytes")
            h.require(type(size) is int and 0 <= size <= 96 << 20, "Invalid session response size")
            body = self.process.stdout.read(size)
            h.require(len(body) == size, "Incomplete session response")
            return meta, body
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, prior)


def checkpoint(day, progress, state):
    progress.update(state=state, updated=h.now().isoformat())
    path = BASE / f"{day}.json"
    with NamedTemporaryFile(dir=BASE, delete=False) as tmp:
        tmp.write(json.dumps(progress, sort_keys=True, indent=2).encode())
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def backup_break(clock):
    if 28 <= clock.minute < 42:
        return clock.replace(minute=42, second=0, microsecond=0)


def ensure_ready(clock):
    h.space(h.HOME)
    checked = h._backup_status(h.HOME, clock)
    # Require both jobs to have finished since the most recent :35 backup.
    due = clock.replace(minute=35, second=0, microsecond=0)
    if clock.minute < 35:
        due -= timedelta(hours=1)
    h.require(all(datetime.fromisoformat(job["checked"]) >= due for job in checked.values()),
              "Waiting for the latest scheduled backup")


def pause_until(moment, session):
    while (delay := (moment - h.now()).total_seconds()) > 0:
        if session.process.poll() is not None:
            raise ValueError("Pi session closed while waiting")
        time.sleep(min(delay, 15))


def pending(db, deferred):
    for job in h.jobs(db):
        kind, market, *_ = job.split()
        if kind in h.KINDS and market != "US":
            return
        if market != "MONEY" and job not in deferred:
            yield job


def pilot_ok(db, group):
    if len(group) != 3 or [j.split()[0] for j in group] != list(h.KINDS):
        return False
    if len({j.split(" ",1)[1] for j in group}) != 1:
        return False
    for job in group:
        n, flags = db.execute("SELECT rows,issues FROM responses WHERE job=?",(job,)).fetchone()
        if job.startswith("eod ") and (not n or set(json.loads(flags)) - {"zero_volume"}):
            return False
        if not job.startswith("eod ") and set(json.loads(flags)) - {"empty"}:
            return False
    return True


def download(db, session, start, end, progress, log):
    queue = pending(db,progress["deferred"])
    for job in queue:
        clock = h.now()
        if clock >= end:
            return "window_closed"
        h.require(clock >= start, "Clock moved before the scheduled start")
        if backup_break(clock):
            return "backup_break"
        ensure_ready(clock)
        is_data = job.split()[0] in h.KINDS
        remaining = MAX_REQUESTS - progress["requested"]
        if remaining <= 0 or is_data and remaining < 3:
            return "run_limit"
        if is_data:
            size = min(remaining, MAX_GROUP if progress["pilot_verified"] else 3)
            group = [job, *islice(queue, size - 1)]
            h.require(len(group) >= 2, "Partial history group needs review")
            planned = group
        else:
            planned = job
        progress["requested"] += len(planned) if is_data else 1
        progress["current"] = job
        log("downloading")
        reply, raw = session.exchange(planned)
        if reply["status"] == "budget":
            return "quota_stop"
        h.space(h.HOME)
        if not is_data:
            if reply["status"] == "http" and reply.get("code") in (403,404):
                progress["deferred"][job] = reply["code"]
                h.require(len(progress["deferred"]) < 5, "Repeated directory refusals")
                continue
            h.require(reply["status"]=="ok", "Directory request stopped")
            h.save(db,job,reply,raw)
            progress["directories"] += 1
            info = reply
        else:
            before = db.execute("SELECT count(*) FROM responses").fetchone()[0]
            try:
                info = h.receive_group(db,group,reply=(reply,raw))
            finally:
                progress["histories"] += db.execute("SELECT count(*) FROM responses").fetchone()[0] - before
            if not progress["pilot_verified"]:
                h.require(pilot_ok(db,group), "First live ticker requires review")
                progress["pilot_verified"] = True
        progress.pop("current",None)
        if info["available_before"] <= 1:
            return "quota_stop"
    return "eligible_queue_finished"


@contextmanager
def archive(path, write):
    h.require(h.ROOT.resolve()==h.ROOT and path.is_file() and not path.is_symlink(),
              "Expected an existing private archive")
    with (h.ROOT/".lock").open("rb") as lock:
        mode = fcntl.LOCK_EX if write else fcntl.LOCK_SH
        fcntl.flock(lock, mode | fcntl.LOCK_NB)
        with closing(h.connection(path,create=write)) as db:
            yield db


def run(vintage, day):
    start = datetime.combine(day, datetime.min.time(), UTC)
    end = start + timedelta(hours=3, minutes=28)
    path = h.ROOT / f"{vintage}.sqlite"
    h.require(start-timedelta(minutes=80) <= h.now() < end and vintage < day, "Outside arming window")
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    progress = dict(vintage=str(vintage), starts=start.isoformat(), ends=end.isoformat(),
                    requested=0, directories=0, histories=0, pilot_verified=False, deferred={})

    def log(state):
        checkpoint(day,progress,state)

    with (BASE / f"{day}.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = BASE / f"{day}.started"
        h.require(not marker.exists(), "One-shot session has already started")
        try:
            log("checking")
            h.space(h.HOME)
            h._backup_status(h.HOME,h.now())
            with archive(path,False) as db:
                h.verify(db)
                h.require(db.execute("SELECT 1 FROM responses WHERE job='active US'").fetchone(),
                          "Missing US directory")
                h.require(not db.execute("SELECT 1 FROM responses WHERE job LIKE 'eod %' OR job LIKE 'div %' "
                                         "OR job LIKE 'splits %'").fetchone(), "Pilot already started")
                progress["baseline"] = db.execute("SELECT count(*) FROM responses").fetchone()[0]
            with Session(day) as session:
                session.ready()
                log("armed")
                pause_until(start,session)
                while True:
                    clock = h.now()
                    if clock >= end:
                        state = "window_closed"
                        break
                    pause = backup_break(clock)
                    if pause:
                        log("backup_break")
                        pause_until(min(pause,end),session)
                        continue
                    session.ready()
                    ensure_ready(h.now())
                    with archive(path,True) as db:
                        if not progress["requested"]:
                            h.verify(db)
                        count = db.execute("SELECT count(*) FROM responses").fetchone()[0]
                        h.require(count == progress["baseline"]+progress["directories"]+progress["histories"],
                                  "Archive changed outside this session")
                        if not progress["requested"]:
                            marker.touch(mode=0o600,exist_ok=False)
                        state = download(db,session,start,end,progress,log)
                    if state != "backup_break":
                        break
            log("verifying")
            with archive(path,False) as db:
                h.verify(db)
                progress["archive"] = h.summary(db)
            log(state)
        except Exception as exc:
            progress["error"] = str(exc)[:220] if type(exc) is ValueError else type(exc).__name__
            log("stopped")
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vintage",type=date.fromisoformat)
    parser.add_argument("day",type=date.fromisoformat)
    args = parser.parse_args()
    os.umask(0o077)
    run(args.vintage,args.day)
