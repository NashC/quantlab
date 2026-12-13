"""Version and replay approved historical datasets without running a study."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from quantlab import action_corrections
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _store, _writer
from quantlab.history_events import _issuer_documents
from quantlab.history_qualification import qualify
from quantlab.history_sources import _read
from quantlab.records import now


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Record has duplicate JSON fields")
    return fields


def _approval(raw: bytes, report: dict, qualification_sha256: str) -> dict:
    approval = json.loads(raw, object_pairs_hook=_unique_fields)
    if (not isinstance(approval, dict)
            or approval.keys() != {"schema_version", "decision", "approved_at_utc", "snapshot_sha256",
                                   "qualification_sha256"}
            or type(approval["schema_version"]) is not int or approval["schema_version"] != 1
            or approval["decision"] != "approve"):
        raise ValueError("Expected an explicit dataset approval record")
    if (approval["snapshot_sha256"] != report["verified_snapshot"]
            or approval["qualification_sha256"] != qualification_sha256):
        raise ValueError("Approval does not identify the exact snapshot and qualification report")
    value = approval["approved_at_utc"]
    if not isinstance(value, str):
        raise ValueError("Use an ISO 8601 UTC approval timestamp")
    try:
        approved = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Use an ISO 8601 UTC approval timestamp") from exc
    observed = datetime.fromisoformat(report["current_assessment"]["observed_at_utc"])
    if approved.utcoffset() != timedelta(0) or not observed <= approved <= now():
        raise ValueError("Use a UTC approval timestamp between the snapshot capture and now")
    return approval


def _last_evidence_time(folder: Path, events: dict) -> datetime:
    """Check chronology against the exact independent record bound by qualification."""
    issuer = events["source"] == "issuer"
    raw = _read(folder / ("evidence.json" if issuer else "receipt.json"))
    if digest(raw) != events["evidence_sha256"]:
        raise ValueError("Independent evidence changed after qualification")
    record = json.loads(raw)
    if issuer:
        received = [item["received"] for item in _issuer_documents(record)]
    else:
        received = [entry["received"] for entry in record["files"].values()]
        if "completed" in record:
            received.append(record["completed"])
    return max(map(datetime.fromisoformat, received))


def _receipt(report: dict, approval_raw: bytes, qualification_raw: bytes, evidence: Path) -> dict:
    qualification_sha256 = digest(qualification_raw)
    approval = _approval(approval_raw, report, qualification_sha256)
    last_received = _last_evidence_time(evidence, report["independent_events"])
    if datetime.fromisoformat(approval["approved_at_utc"]) < last_received:
        raise ValueError("Approval predates receipt of the independent evidence")
    return dict(
        schema_version=2,
        purpose="historical_dataset_release",
        status="APPROVED",
        snapshot_sha256=report["verified_snapshot"],
        normalized_sha256=report["current_assessment"]["normalized_sha256"],
        evidence_sha256=report["independent_events"]["evidence_sha256"],
        qualification_sha256=qualification_sha256,
        approval_sha256=digest(approval_raw),
        approved_at_utc=approval["approved_at_utc"],
        first_session=report["start"],
        last_session=report["through"],
        symbols=sorted(report["funds"]),
    )


def _qualification(home: Path, snapshot: str, evidence: Path, *, symbols, start, through) -> dict:
    report = qualify(home, snapshot, evidence=evidence, symbols=symbols, start=start, through=through)
    if report["status"] != "PASS":
        raise ValueError("Snapshot is blocked. Review the history qualify report before release")
    return report


def _bind_decisions(home, report, receipt, pins):
    """Check only the pinned chains on replay. New releases use the current heads."""
    if not isinstance(pins, dict) or pins.keys() - report["funds"].keys():
        raise ValueError("Unexpected action decision scope")
    applied = {}
    for symbol, tip in pins.items():
        revision = action_corrections.replay(home, tip)
        if revision["snapshot_sha256"] != report["verified_snapshot"] or revision["symbol"] != symbol:
            raise ValueError("Action decision belongs to a different capture or fund")
        entries = list(action_corrections.in_scope(
            revision, report["start"], report["through"], report["current_assessment"]["through"]))
        if not entries:
            continue
        if any(row["status"] != "CONFIRMED" for row in entries):
            raise ValueError(f"Unresolved or corrected action for {symbol} blocks release")
        if datetime.fromisoformat(revision["decided_at_utc"]) > datetime.fromisoformat(receipt["approved_at_utc"]):
            raise ValueError(f"Approval predates the latest action decision for {symbol}")
        applied[symbol] = tip
    if applied:
        return dict(receipt, schema_version=3, correction_sha256=applied)
    return receipt


def publish_release(home: Path, snapshot: str, *, evidence: Path, approval: Path,
                    symbols=None, start: date | None = None, through: date | None = None) -> dict:
    """Publish a release for the exact qualification reviewed by the owner."""
    report = _qualification(home, snapshot, evidence, symbols=symbols, start=start, through=through)
    report_bytes = json_bytes(report)
    if approval.is_symlink() or not approval.is_file():
        raise ValueError("Expected a regular dataset approval file")
    approval_bytes = approval.read_bytes()
    receipt = _receipt(report, approval_bytes, report_bytes, evidence)
    with _writer(home, "releases") as captures:
        pins = {s: tip for (key, s), tip in action_corrections.tips(home).items()
                if key == snapshot and s in report["funds"]}
        receipt = _bind_decisions(home, report, receipt, pins)
        key = digest(json_bytes(receipt))
        try:
            _store(captures, receipt, [{"qualification": report_bytes, "approval": approval_bytes}])
        except FileExistsError:
            if (_blob(captures, key) != json_bytes(receipt)
                    or _blob(captures.parent / "objects", receipt["qualification_sha256"]) != report_bytes
                    or _blob(captures.parent / "objects", receipt["approval_sha256"]) != approval_bytes):
                raise ValueError("Existing history release differs from the approved receipt")
    return dict(release_sha256=key, **receipt)


def verify_release(home: Path, key: str, *, evidence: Path) -> dict:
    """Replay an approved release and require the original evidence and qualification."""
    root = _directory(home / "history")
    raw = _blob(root / "releases", key)
    receipt = json.loads(raw)
    if (not isinstance(receipt, dict)
            or type(receipt.get("schema_version")) is not int or receipt["schema_version"] not in (2, 3)
            or receipt.get("purpose") != "historical_dataset_release" or receipt.get("status") != "APPROVED"):
        raise ValueError("Expected a history release with an archived approval record")
    archived_report = _blob(root / "objects", receipt["qualification_sha256"])
    archived_approval = _blob(root / "objects", receipt["approval_sha256"])
    reviewed = json.loads(archived_report)
    report = _qualification(
        home, receipt["snapshot_sha256"], evidence, symbols=tuple(reviewed["funds"]),
        start=date.fromisoformat(reviewed["start"]), through=date.fromisoformat(reviewed["through"]),
    )
    if json_bytes(report) != archived_report:
        raise ValueError("History release replay differs from the approved qualification or receipt")
    rebuilt = _receipt(report, archived_approval, archived_report, evidence)
    if receipt["schema_version"] == 3:
        rebuilt = _bind_decisions(home, report, rebuilt, receipt.get("correction_sha256"))
    if json_bytes(rebuilt) != raw:
        raise ValueError("History release replay differs from the approved qualification or receipt")
    return dict(release_sha256=key, **rebuilt)
