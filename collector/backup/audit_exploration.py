"""Verify the fixed exploratory comparison locally or in an isolated selective Restic restore."""

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import backup as b
from quantlab import explore, explore_audit, explore_inputs
from quantlab.codec import digest, json_bytes
from quantlab.eodhd_history import _backup_status
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.records import record


def _name(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value),
            "Invalid recovery name")
    return value


def _plan(package, pin):
    raw = explore_inputs._read(package / "verification.json", 1 << 20)
    require(digest(raw) == pin, "Comparison package differs from the original attempt log")
    plan = json.loads(raw)
    require(plan["research_authorized"] is False and plan["state"] == "EXPLORATORY"
            and plan["configuration_and_results_match"] is True, "Invalid exploratory comparison record")
    require(re.fullmatch("[a-f0-9]{64}", plan["old_bundle_sha256"]), "Invalid local bundle digest")
    expected = {f"inputs/{plan['old_bundle_sha256']}/{file}"
                for file in ("manifest.json", "dataset.json", "quality.json.gz")}
    expected.update(_name(plan[key]) for key in ("original_receipt", "d5_receipt"))
    require(len(expected) == 5 and set(plan["files"]) == expected, "Incomplete comparison package")
    return plan


def _compare(package, handoff, pin):
    plan = _plan(package, pin)
    require(_name(plan["handoff_name"]) == handoff.name, "Wrong handoff directory")
    proof = explore_inputs._read(handoff / "source-restore.json", 1 << 20)
    require(digest(proof) == plan["input_receipt_sha256"], "Unmatched source restore receipt")
    source = json.loads(proof)
    cp = plan["checkpoint"]
    require(source["backup_integrity"] == "PASS" and source["method"] == "encrypted_snapshot_restore"
            and source["checkpoint"] == dict(responses=cp["responses"], sha256=cp["source_sha256"]),
            "Restored source checkpoint mismatch")
    local = package / "inputs" / plan["old_bundle_sha256"]
    checks = []
    for folder, expected, name in ((local, None, plan["original_receipt"]),
                                   (handoff, plan["handoff_sha256"], plan["d5_receipt"])):
        dataset, inputs = explore_inputs.read_bundle(folder, expected)
        require(inputs["dataset_sha256"] == plan["same_dataset_sha256"] and dataset["checkpoint"] == cp,
                "Incompatible input checkpoints")
        if expected is None:
            hashes = (inputs["bundle_sha256"], inputs["dataset_sha256"], inputs["quality_sha256"])
            for file, sha in zip(("manifest.json", "dataset.json", "quality.json.gz"), hashes, strict=True):
                require(plan["files"][str((local / file).relative_to(package))] == sha, "Local pin hash mismatch")
        raw = explore_inputs._read(package / name, 128 << 20)
        require(digest(raw) == plan["files"][name], "Saved comparison checksum mismatch")
        receipt = json.loads(raw)
        require(json_bytes(receipt) == raw and receipt["config"] == plan["config"]
                and receipt["provenance"]["dirty"] is False, "Unverified comparison settings")
        # The first receipt predates explicit lag and path diagnostics.
        independent = explore_audit.audit(dataset, receipt)
        simulated = explore.replay(dataset, inputs, receipt, legacy=expected is None)
        require(independent["result_sha256"] == plan["result_sha256"] == simulated["result_sha256"]
                and independent["ledger_sha256"] == plan["ledger_sha256"]
                and independent["sessions"] == plan["common_sessions"], "Recovered comparison mismatch")
        checks.append(independent)
    require(checks[0] == checks[1], "The two independent audits disagree")
    return dict(comparison=checks[0], manifest_sha256=pin, handoff_sha256=plan["handoff_sha256"],
                checkpoint=cp, receipt_sha256={name: plan["files"][name] for name in
                                             (plan["original_receipt"], plan["d5_receipt"])})


def _inventory(folders):
    checkpoint = json.loads((b.BASE / "research.json").read_bytes())
    current = _backup_status(b.LAB, now())["research"]
    require(checkpoint["snapshot"] == current["snapshot"]
            and checkpoint["protection_version"] == b.PROTECTION_VERSION
            and checkpoint["research_checksum"] == b.research_checksum(checkpoint),
            "Invalid research checkpoint")
    prefixes = tuple(str(folder.relative_to(b.HOME)) + "/" for folder in folders)
    protected = {k: v for k, v in checkpoint["authority"].items() if k.startswith(prefixes)}
    require(len(protected) == 10 and protected == b.manifest(b.HOME, folders),
            "The latest verified research snapshot does not cover both exact packages")
    return checkpoint, protected


def _recover(folders, pin):
    checkpoint, protected = _inventory(folders)
    required = sum((b.HOME / name).stat().st_size for name in protected)
    require(shutil.disk_usage(b.BASE).free > required + b.GIB, "Insufficient restore space")
    b.inventory("research", checkpoint)
    with TemporaryDirectory(dir=b.BASE, prefix="explore-restore-") as work:
        b.restic("research", "restore", checkpoint["snapshot"], "--verify", "--target", work,
                 "--include", str(folders[0]), "--include", str(folders[1]))
        home = Path(work) / b.HOME.relative_to("/")
        restored = [home / folder.relative_to(b.HOME) for folder in folders]
        require(all(p.resolve() == p for p in restored) and b.manifest(home, restored) == protected,
                "Restored files differ from the verified inventory")
        report = _compare(*restored, pin)
    require(_inventory(folders) == (checkpoint, protected), "Research checkpoint changed during restore")
    return dict(**report, snapshot=checkpoint["snapshot"], restored_files=len(protected),
                inventory_sha256=digest(json_bytes(protected)))


def verify(package, pin, restore):
    require(package.parent == b.LAB / "recovery" and package.resolve() == package,
            "Use the original recovery directory")
    _name(package.name)
    plan = _plan(package, pin)
    handoff = package.parent / _name(plan["handoff_name"])
    require(handoff.resolve() == handoff and package != handoff, "Invalid handoff path")
    result = _recover([package, handoff], pin) if restore else _compare(package, handoff, pin)
    return dict(**result, state="RESTORE_VERIFIED" if restore else "LOCAL_VERIFIED",
                checked_utc=now().isoformat(), research_authorized=False, verifier=_provenance())


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="Independent verification.json digest from the attempt log")
    parser.add_argument("--restore", action="store_true", help="Restore both packages from the verified research vault")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        explore_inputs.private_output(args.out)
        require(not args.out.resolve().is_relative_to(b.LAB / "recovery")
                and not args.out.exists() and not args.out.is_symlink(), "Choose a new proof outside recovery")
        result = verify(args.package, args.sha256, args.restore)
        record(args.out, result)
        print(json.dumps(dict(state=result["state"], sessions=result["comparison"]["sessions"],
                              resets=result["comparison"]["resets"], restored_files=result.get("restored_files", 0),
                              research_authorized=False)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, b.Failure) as exc:
        parser.exit(1, f"Comparison verification failed ({exc})\\n")
