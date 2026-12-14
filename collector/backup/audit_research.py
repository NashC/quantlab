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


def _checkpoint(study):
    checkpoint = json.loads((b.BASE / "research.json").read_bytes())
    status = json.loads((b.BASE / "status.json").read_bytes())["research"]
    b.require(status.get("ok") is True and checkpoint["snapshot"] == status["snapshot"]
              and checkpoint["restored"] == status["restored"]
              and checkpoint["snapshot"] in checkpoint["verified_ids"]
              and checkpoint["protection_version"] == b.PROTECTION_VERSION == 3
              and checkpoint["research_checksum"] == b.research_checksum(checkpoint)
              and not (b.BASE / "research.pending").exists(), "refresh research backup")
    b.require(checkpoint["authority"].get(f"{b.LAB.name}/history/research/{study}") == study,
              "study not protected by this snapshot")
    return checkpoint


def audit(study):
    from quantlab import research_workflow

    b.require(re.fullmatch("[0-9a-f]{64}", study), "expected a complete study ID")
    checkpoint = _checkpoint(study)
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
        # Only trusted checkout code runs. Verify the original mandate, inputs and both sets
        # of ledgers from the restore, even when the archive's newer decisions have changed.
        result = research_workflow.execute(Path(tmp) / b.LAB.relative_to("/"), study, replay=True)
    b.protect_history(checkpoint["authority"], b.protected_files(b.manifest(b.HOME, b.ROOTS)))
    b.require(_checkpoint(study) == checkpoint, "checkpoint changed during audit")
    return dict(restore="VERIFIED", snapshot=checkpoint["snapshot"], checked_at_utc=b.stamp(),
                study_sha256=study, study_status=result["status"], ledgers=len(result["ledgers"]),
                protected_files=len(checkpoint["authority"]), research_authorized=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", help="existing general research study SHA-256")
    try:
        print(json.dumps(audit(parser.parse_args().study), sort_keys=True))
    except (b.Failure, OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Study restore check failed: {exc}")
