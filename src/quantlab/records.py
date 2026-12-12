"""Local append-only run events and atomic artifact publication."""

import fcntl
import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import UUID, uuid4

from quantlab.codec import digest, json_bytes


def now() -> datetime:
    return datetime.now(UTC)


def read_json(path: Path):
    return json.loads(path.read_bytes())


def _sync(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def record(path: Path, entry, *, deadline=None) -> None:
    """Publish a fully written event exclusively, even with concurrent CLI callers."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent) as temporary:
        temporary.write(json_bytes(entry))
        temporary.flush()
        os.fsync(temporary.fileno())
        if deadline is not None and now() > deadline:
            raise ValueError("Deadline passed before commitment")
        os.link(temporary.name, path)
        _sync(path.parent)


@contextmanager
def attempt(home: Path, operation: str, data_kind, stage, clock=now, **context):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    runs = home / "runs"
    runs.mkdir(mode=0o700, exist_ok=True)
    _sync(home)
    run = runs / str(uuid4())
    run.mkdir(mode=0o700)
    _sync(runs)
    with (run / ".lock").open("xb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        timestamp = clock()
        started = {
            "run_id": run.name, "operation": operation, "family": "trend-v1",
            "data_kind": data_kind, "stage": stage, "started_at_utc": timestamp, "recorded_at_utc": timestamp,
            **context,
        }
        record(run / "01-started.json", started)
        try:
            yield run, started
        except Exception as exc:
            if not (run / "02-completed.json").exists():
                record(run / "02-failed.json", {
                    **started, "recorded_at_utc": clock(), "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                })
            raise


def complete(run: Path, started: dict, clock=now, **outcome) -> None:
    record(run / "02-completed.json", {
        **started, **outcome, "recorded_at_utc": clock(), "status": "completed",
    })


def run_path(home: Path, run_id: str) -> Path:
    if str(UUID(run_id)) != run_id:
        raise ValueError("Expected a canonical run UUID")
    return home / "runs" / run_id


def publish(run: Path, files: dict[str, bytes]) -> dict[str, str]:
    with TemporaryDirectory(dir=run, prefix=".publish-") as tmp:
        staging = Path(tmp) / "artifacts"
        staging.mkdir(mode=0o700)
        for name, contents in files.items():
            path = staging / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as destination:
                destination.write(contents)
                destination.flush()
                os.fsync(destination.fileno())
        for directory, _, _ in os.walk(staging, topdown=False):
            _sync(Path(directory))
        os.rename(staging, run / "artifacts")
        _sync(run)
    return {name: digest(contents) for name, contents in files.items()}


def list_runs(home: Path):
    entries = []
    for start_path in (home / "runs").glob("*/01-started.json"):
        started = read_json(start_path)
        run = start_path.parent
        status = _active_status(run)
        entry = dict(started, status=status)
        for filename in ("02-completed.json", "02-failed.json"):
            path = run / filename
            if path.is_file():
                entry = read_json(path)
                break
        failure = run / "02-failed.json"
        if entry["status"] == "completed" and failure.is_file():
            entry["failure_before_recovery"] = read_json(failure)
        decision = run / "03-decision.json"
        if decision.exists():
            entry["owner_decision"] = read_json(decision)
        entry.setdefault("started_at_utc", started["recorded_at_utc"])
        entries.append(entry)
    yield from sorted(entries, key=lambda entry: (entry["started_at_utc"], entry["run_id"]))


def _active_status(run: Path) -> str:
    try:
        with (run / ".lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return "running"
    except FileNotFoundError:
        # A restored archive may omit the transient lock file.
        return "interrupted"
    return "interrupted"
