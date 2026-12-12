"""Shared code and receipt verification."""

import os
import platform
import subprocess
from importlib.metadata import distributions
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.records import list_runs, read_json, run_path

ROOT = Path(__file__).resolve().parents[2]


def _git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL)


def _provenance() -> dict:
    names = _git(
        "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
        "src", "specs", "tests", "pyproject.toml", "uv.lock", ".python-version", "PROTOCOL.md", "DESIGN.md", "DATA.md",
    )
    files = {}
    for name in sorted(set(os.fsdecode(name) for name in names.split(b"\0") if name)):
        path = ROOT / name
        if path.is_symlink():
            raise ValueError(f"Code lineage cannot use a symlink: {name}")
        files[name] = digest(path.read_bytes()) if path.is_file() else None
    return {
        "commit": _git("rev-parse", "HEAD").decode().strip(),
        "code_sha256": digest(json_bytes(files)),
        "lock_sha256": files["uv.lock"],
        "dirty": bool(_git("status", "--porcelain", "--untracked-files=normal")),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "uv": subprocess.check_output(["uv", "--version"], text=True).strip(),
        "packages": sorted([[item.metadata["Name"], item.version] for item in distributions()]),
    }


def _verified_files(run: Path, receipt: dict) -> dict[str, bytes]:
    result = {}
    for name, expected in receipt["artifacts"].items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Invalid archived artifact path")
        content = (run / "artifacts" / path).read_bytes()
        if digest(content) != expected:
            raise ValueError(f"Archived artifact hash mismatch: {name}")
        result[name] = content
    return result


def _completed_receipt(run: Path) -> dict:
    receipt = read_json(run / "02-completed.json")
    if receipt["run_id"] != run.name or receipt["status"] != "completed":
        raise ValueError("Completed receipt does not match its run directory")
    return receipt


def _matches_replay(entry, receipt):
    return (
        entry["operation"] == "replay" and entry.get("parent") == receipt["run_id"]
        and entry["status"] == "completed"
        and entry.get("snapshot_sha256") == receipt["snapshot_sha256"]
        and entry.get("requested_snapshot_sha256") == receipt["snapshot_sha256"]
        and entry.get("verified_sha256") == receipt["artifacts"]
        and entry["data_kind"] == receipt["data_kind"] and entry["stage"] == receipt["stage"]
    )


def matching_replay(home, receipt):
    replays = (entry for entry in list_runs(home) if _matches_replay(entry, receipt))
    replay = max(replays, key=lambda entry: (entry["recorded_at_utc"], entry["run_id"]), default=None)
    if replay is None:
        raise ValueError("Complete a matching replay before recording the decision")
    return replay


def verified_finish(home, receipt):
    """Validate the specific replay signed off by the owner, even if others exist."""
    decision = read_json(run_path(home, receipt["run_id"]) / "03-decision.json")
    replay = _completed_receipt(run_path(home, decision["replay_run_id"]))
    if (decision["owner_disposition"] != "finish" or not _matches_replay(replay, receipt)
            or decision["report_sha256"] != receipt["artifacts"]["report.md"]
            or any(decision[key] != receipt[key] for key in ("run_id", "snapshot_sha256", "stage", "data_kind"))
            or decision.get("computed_disposition") != receipt.get("disposition")):
        raise ValueError("Owner finish decision does not match its run and replay")
    return decision
