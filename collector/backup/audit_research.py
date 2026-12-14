"""Restore the Mac's verified research snapshot in isolation and replay one existing study."""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import backup as b


def _checkpoint(study_path):
    checkpoint = json.loads((b.BASE / "research.json").read_bytes())
    status = json.loads((b.BASE / "status.json").read_bytes())["research"]
    b.require(status.get("ok") is True and checkpoint["snapshot"] == status["snapshot"]
              and checkpoint["restored"] == status["restored"]
              and checkpoint["snapshot"] in checkpoint["verified_ids"]
              and checkpoint["protection_version"] == b.PROTECTION_VERSION == 3
              and checkpoint["research_checksum"] == b.research_checksum(checkpoint)
              and not (b.BASE / "research.pending").exists(), "refresh research backup")
    b.require(checkpoint["authority"].get(study_path) == Path(study_path).name,
              "study not protected by this snapshot")
    return checkpoint


def audit(study, *, treasury_events=None):
    b.require(re.fullmatch("[0-9a-f]{64}", study), "expected a complete study ID")
    if treasury_events is not None:
        b.require(treasury_events.parts and not treasury_events.is_absolute() and ".." not in treasury_events.parts,
                  "Treasury evidence must be relative to the QuantLab archive")
    collection = "research" if treasury_events is None else "market-studies"
    study_path = f"{b.LAB.name}/history/{collection}/{study}"
    checkpoint = _checkpoint(study_path)
    b.protect_history(checkpoint["authority"], b.protected_files(b.manifest(b.HOME, b.ROOTS)))
    b.inventory("research", checkpoint)
    stats = json.loads(b.restic("research", "stats", checkpoint["snapshot"], "--mode", "restore-size", "--json"))
    required = stats["total_size"]
    b.require(type(required) is int and required >= 0, "invalid snapshot restore size")
    b.require(shutil.disk_usage(b.BASE).free > required + b.GIB, "low space for restore")
    with tempfile.TemporaryDirectory(prefix="study-check-", dir=b.BASE) as tmp:
        restored = b.restore_research(checkpoint["snapshot"], Path(tmp))
        b.require(b.fingerprint(restored) == checkpoint["digest"] and len(restored) == checkpoint["files"]
                  and b.protected_files(restored) == checkpoint["authority"], "restored inventory mismatch")
        # Run trusted checkout code with evidence and ledgers from the selected restore.
        lab = Path(tmp) / b.LAB.relative_to("/")
        if treasury_events is None:
            from quantlab import research_workflow

            result = research_workflow.execute(lab, study, replay=True)
            study_status, ledgers = result["status"], len(result["ledgers"])
        else:
            from quantlab import study_workflow

            result = study_workflow.workflow(lab, lab / treasury_events, study=study)
            b.require(result["status"] == "VERIFIED" and result["pins"]["study"] == study,
                      "Treasury confirmation did not verify the selected study")
            study_status, ledgers = result["status"], result["verification"]["ledgers"]
    b.protect_history(checkpoint["authority"], b.protected_files(b.manifest(b.HOME, b.ROOTS)))
    b.require(_checkpoint(study_path) == checkpoint, "checkpoint changed during audit")
    return dict(restore="VERIFIED", snapshot=checkpoint["snapshot"], checked_at_utc=b.stamp(),
                study_sha256=study, study_status=study_status, ledgers=ledgers,
                protected_files=len(checkpoint["authority"]), research_authorized=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", help="existing study SHA-256")
    parser.add_argument("--treasury-events", type=Path,
                        help="for the Treasury study, the original evidence folder relative to the backed-up archive")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.study, treasury_events=args.treasury_events), sort_keys=True))
    except (b.Failure, OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Study restore check failed: {exc}")
