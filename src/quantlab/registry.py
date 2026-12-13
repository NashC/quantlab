"""Read-only experiment index over local receipts. Never issue or replay a release."""

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from quantlab.contracts import DataKind, Stage
from quantlab.lineage import _completed_receipt, _matches_replay
from quantlab.records import list_runs, read_json, run_path
from quantlab.release import FAMILY, frozen, verified_claim


def _utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("Expected a UTC archive timestamp")
    return stamp


def _check_start(run, receipt):
    started = read_json(run / "01-started.json")
    keys = ("run_id", "operation", "family", "stage", "data_kind", "started_at_utc",
            "registration", "preparation", "freeze", "parent", "candidate", "requested_snapshot_sha256")
    if (started["run_id"] != run.name or any(started.get(k) != receipt.get(k) for k in keys)
            or _utc(started["recorded_at_utc"]) > _utc(receipt["recorded_at_utc"])):
        raise ValueError("Historical receipt contradicts the start event")


def _check_replay(home, replay, receipt):
    run = run_path(home, replay["run_id"])
    saved = _completed_receipt(run)
    _check_start(run, saved)
    if (not _matches_replay(saved, receipt) or saved["family"] != receipt["family"]
            or _utc(saved["recorded_at_utc"]) < _utc(receipt["recorded_at_utc"])):
        raise ValueError("Mismatched historical replay receipt")


def review(home: Path, receipt: dict, files: dict, replay: dict | None) -> dict | None:
    """Bind the decision to the replay actually cited, even after a later replay."""
    run = run_path(home, receipt["run_id"])
    _check_start(run, receipt)
    path = run / "03-decision.json"
    if replay:
        _check_replay(home, replay, receipt)
    if replay and receipt["operation"] == "evaluate":
        # Check the historical seal against the archived freeze, even on a
        # restored, read-only copy. No live authority or market inputs needed.
        freeze = run_path(home, receipt["freeze"])
        _check_start(freeze, _completed_receipt(freeze))
        plan, _ = frozen(home, receipt["freeze"], replay=True)
        claim = verified_claim(plan, run, receipt, files)
        if claim["family"] != FAMILY:
            raise ValueError("Frozen family mismatch")
    if not path.exists():
        return None
    decision = read_json(path)
    cited = _completed_receipt(run_path(home, decision["replay_run_id"]))
    if (not replay or not _matches_replay(cited, receipt)
            or decision["owner_disposition"] not in ("stop", "fix", "finish")
            or any(decision[key] != receipt[key] for key in ("run_id", "snapshot_sha256", "data_kind", "stage"))
            or decision.get("computed_disposition") != receipt.get("disposition")
            or decision["report_sha256"] != receipt["artifacts"]["report.md"]
            or not isinstance(decision.get("note"), str) or not decision["note"].strip()
            or not _utc(receipt["recorded_at_utc"]) <= _utc(cited["recorded_at_utc"]) <= _utc(decision["recorded_at_utc"])):
        raise ValueError("Owner decision does not match its archived run and replay")
    _check_replay(home, cited, receipt)
    # Never include the private note in a page, even in hidden JSON.
    return {key: decision[key] for key in (
        "owner_disposition", "recorded_at_utc", "replay_run_id", "report_sha256",
    )}


def _check_journal(home: Path) -> None:
    # list_runs discovers attempts by start file. A partial restore must not make
    # completed experiments disappear or silently drop a recorded owner decision.
    folder = home / "runs"
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("Expected a private archive with a runs directory")
    for run in folder.iterdir():
        if run.is_symlink():
            raise ValueError("Unexpected link in the research journal")
        if not run.is_dir():
            continue
        start = run / "01-started.json"
        done = run / "02-completed.json"
        decision = run / "03-decision.json"
        if any(f.is_symlink() for f in (start, done, decision, run / "02-failed.json", run / "sealed.json")):
            raise ValueError("Unexpected linked research event")
        if decision.exists() and not done.is_file():
            raise ValueError("Owner decision without a completed run")
        if not start.is_file():
            if any((run / name).exists() for name in ("02-completed.json", "02-failed.json", "sealed.json", "artifacts")):
                raise ValueError("Missing start event in the research journal")
            continue  # A new attempt may still be creating its start record.
        if run_path(home, read_json(start)["run_id"]) != run:
            raise ValueError("Mismatched run directory")
        if done.exists():
            _check_start(run, _completed_receipt(run))


def history(home: Path) -> tuple[Counter, list[dict]]:
    """Count attempts separately from outcomes. Omit fixtures and paper activity."""
    _check_journal(home)
    events = list(list_runs(home))
    counts = Counter()
    runs = []
    if sum(e["operation"] == "evaluate" and e["status"] == "completed" for e in events) > 1:
        raise ValueError("Conflicting completed historical releases")
    stages = {"develop": Stage.EXPLORATORY, "evaluate": Stage.FROZEN_HISTORICAL}
    for event in events:
        operation = event["operation"]
        if operation not in stages:
            continue
        counts[operation] += 1
        if event["status"] != "completed":
            continue
        if (event["data_kind"] != DataKind.MARKET or event["stage"] != stages[operation]
                or event["family"] != "trend-v1"):
            raise ValueError("Unexpected historical run identity")
        run = run_path(home, event["run_id"])
        receipt = _completed_receipt(run)
        _check_start(run, receipt)
        if any(event.get(key) != value for key, value in receipt.items()):
            raise ValueError("Inconsistent historical receipt")
        # A pending release contributes to the attempt count, but automatic
        # discovery must never open its outcome-bearing files.
        if operation == "evaluate":
            replay = next((e for e in events if _matches_replay(e, receipt)), None)
            if replay is None:
                if "owner_decision" in event:
                    raise ValueError("Frozen owner decision without a matching replay")
                counts["pending"] += 1
                continue
            _check_replay(home, replay, receipt)
            # The seal gives a lower bound even if a whole attempt directory
            # was lost in a restore. Later attempts cannot replace earlier ones.
            claim = read_json(run / "sealed.json")
            if "attempts" in claim:
                cutoff = _utc(claim["claimed_at_utc"])
                for op in stages:
                    recorded = claim["attempts"][op]
                    available = sum(e["operation"] == op and _utc(e["started_at_utc"]) <= cutoff
                                    for e in events)
                    if type(recorded) is not int or recorded < 0 or recorded > available:
                        raise ValueError("Fewer journal attempts than the frozen claim records")
        runs.append(receipt)
    return counts, sorted(runs, key=lambda r: (_utc(r["recorded_at_utc"]), r["run_id"]), reverse=True)
