"""Version and replay approved historical datasets without running a study."""

import json
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _publish
from quantlab.history_qualification import qualify


def _receipt(report: dict, approval: str, qualification_sha256: str) -> dict:
    if not isinstance(approval, str) or not approval.strip() or not approval.isprintable():
        raise ValueError("Enter a single-line reference to the owner approval")
    return dict(
        schema_version=1,
        purpose="historical_dataset_release",
        status="APPROVED",
        snapshot_sha256=report["verified_snapshot"],
        normalized_sha256=report["current_assessment"]["normalized_sha256"],
        evidence_sha256=report["independent_events"]["evidence_sha256"],
        qualification_sha256=qualification_sha256,
        first_session=report["start"],
        last_session=report["through"],
        symbols=sorted(report["funds"]),
        approval_reference=approval.strip(),
    )


def _qualification(home: Path, snapshot: str, evidence: Path) -> dict:
    report = qualify(home, snapshot, evidence=evidence)
    if report["status"] != "PASS":
        raise ValueError("Snapshot is blocked. Review the history qualify report before release")
    return report


def publish_release(home: Path, snapshot: str, *, evidence: Path, qualification_sha256: str,
                    approval_reference: str) -> dict:
    """Publish a release for the exact qualification reviewed by the owner."""
    report = _qualification(home, snapshot, evidence)
    report_bytes = json_bytes(report)
    if digest(report_bytes) != qualification_sha256:
        raise ValueError("Qualification differs from the reviewed report SHA-256")
    receipt = _receipt(report, approval_reference, qualification_sha256)
    key = digest(json_bytes(receipt))
    try:
        _publish(home, "releases", receipt, [{"qualification": report_bytes}])
    except FileExistsError:
        # Retrying an identical approval returns the same release. A different decision has its own ID.
        root = _directory(home / "history")
        if (_blob(root / "releases", key) != json_bytes(receipt)
                or _blob(root / "objects", qualification_sha256) != report_bytes):
            raise ValueError("Existing history release differs from the approved receipt")
    return dict(release_sha256=key, **receipt)


def verify_release(home: Path, key: str, *, evidence: Path) -> dict:
    """Replay an approved release and require the original evidence and qualification."""
    root = _directory(home / "history")
    raw = _blob(root / "releases", key)
    receipt = json.loads(raw)
    if (not isinstance(receipt, dict)
            or type(receipt.get("schema_version")) is not int or receipt["schema_version"] != 1
            or receipt.get("purpose") != "historical_dataset_release" or receipt.get("status") != "APPROVED"):
        raise ValueError("Expected an approved history release")
    qualification_sha256 = receipt["qualification_sha256"]
    archived_report = _blob(root / "objects", qualification_sha256)
    report = _qualification(home, receipt["snapshot_sha256"], evidence)
    rebuilt = _receipt(report, receipt["approval_reference"], qualification_sha256)
    if json_bytes(report) != archived_report or json_bytes(rebuilt) != raw:
        raise ValueError("History release replay differs from the approved qualification or receipt")
    return dict(release_sha256=key, **rebuilt)
