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
    return _decode_plan(raw, pin)


def _decode_plan(raw, pin):
    require(len(raw) <= 1 << 20 and digest(raw) == pin, "Comparison package differs from the original attempt log")
    plan = json.loads(raw)
    require(plan["research_authorized"] is False and plan["state"] == "EXPLORATORY"
            and plan["configuration_and_results_match"] is True, "Invalid exploratory comparison record")
    require(re.fullmatch("[a-f0-9]{64}", plan["old_bundle_sha256"]), "Invalid local bundle digest")
    expected = {f"inputs/{plan['old_bundle_sha256']}/{file}"
                for file in ("manifest.json", "dataset.json", "quality.json.gz")}
    expected.update(_name(plan[key]) for key in ("original_receipt", "d5_receipt"))
    require(isinstance(plan["attempts"], list) and len(plan["attempts"]) == 2
            and all(re.fullmatch("[0-9a-f]{7,40}", commit) for commit in plan["attempts"]),
            "Invalid comparison revisions")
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
        revision = receipt["provenance"]["commit"]
        require(re.fullmatch("[0-9a-f]{40}", revision) and revision.startswith(plan["attempts"][len(checks)])
                and json_bytes(receipt) == raw and json_bytes(receipt["config"]) == json_bytes(plan["config"])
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


def _checkpoint():
    checkpoint = json.loads((b.BASE / "research.json").read_bytes())
    current = _backup_status(b.LAB, now())["research"]
    require(checkpoint["snapshot"] == current["snapshot"]
            and checkpoint["protection_version"] == b.PROTECTION_VERSION
            and checkpoint["research_checksum"] == b.research_checksum(checkpoint),
            "Invalid research checkpoint")
    return checkpoint


def _inventory(folders, checkpoint, vault_only):
    prefixes = tuple(str(folder.relative_to(b.HOME)) + "/" for folder in folders)
    protected = {k: v for k, v in checkpoint["authority"].items() if k.startswith(prefixes)}
    require([sum(k.startswith(prefix) for k in protected) for prefix in prefixes] == [6, 4]
            and (vault_only or protected == b.manifest(b.HOME, folders)),
            "The latest verified research snapshot does not cover both exact packages")
    return protected


def _restore_size(snapshot, folders, protected):
    listing = b.restic("research", "ls", "--json", "--recursive", snapshot, *map(str, folders))
    sizes = {}
    for line in listing.splitlines():
        entry = json.loads(line)
        if entry.get("struct_type") == "snapshot" or entry.get("type") == "dir":
            continue
        require(entry.get("type") == "file" and type(entry["size"]) is int and entry["size"] >= 0,
                "Unexpected restore entry")
        name = str(Path(entry["path"]).relative_to(b.HOME))
        require(name not in sizes, "Duplicate restore entry")
        sizes[name] = entry["size"]
    require(sizes.keys() == protected.keys(), "Snapshot listing differs from verified inventory")
    return sum(sizes.values())


def _recover(package, pin, *, vault_only=False):
    checkpoint = _checkpoint()
    manifest = package / "verification.json"
    require(checkpoint["authority"].get(str(manifest.relative_to(b.HOME))) == pin,
            "Comparison package absent or changed in verified snapshot")
    if vault_only:
        b.inventory("research", checkpoint)
        plan = _decode_plan(b.restic("research", "dump", checkpoint["snapshot"], str(manifest)), pin)
    else:
        plan = _plan(package, pin)
    handoff = _handoff(package, plan)
    folders = [package, handoff]
    protected = _inventory(folders, checkpoint, vault_only)
    if not vault_only:
        b.inventory("research", checkpoint)
    required = _restore_size(checkpoint["snapshot"], folders, protected)
    require(shutil.disk_usage(b.BASE).free > required + b.GIB, "Insufficient restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="explore-restore-") as work:
        b.restic("research", "restore", checkpoint["snapshot"], "--verify", "--target", work,
                 "--include", str(folders[0]), "--include", str(folders[1]))
        home = Path(work) / b.HOME.relative_to("/")
        restored = [home / folder.relative_to(b.HOME) for folder in folders]
        require(all(p.resolve() == p for p in restored) and b.manifest(home, restored) == protected,
                "Restored files differ from the verified inventory")
        report = _compare(*restored, pin)
        require(b.manifest(home, restored) == protected, "Restored files changed during replay")
    require(_checkpoint() == checkpoint and _inventory(folders, checkpoint, vault_only) == protected,
            "Research checkpoint changed during restore")
    return dict(**report, snapshot=checkpoint["snapshot"], restored_files=len(protected),
                inventory_sha256=digest(json_bytes(protected)), live_files_checked=not vault_only)


def _handoff(package, plan):
    handoff = package.parent / _name(plan["handoff_name"])
    require(handoff.resolve() == handoff and package != handoff, "Invalid handoff path")
    return handoff


def verify(package, pin, restore, *, vault_only=False):
    require(not vault_only or restore, "Use --vault-only with --restore")
    require(package.parent == b.LAB / "recovery" and package.resolve() == package,
            "Use the original recovery directory")
    _name(package.name)
    require(re.fullmatch("[0-9a-f]{64}", pin), "Invalid comparison digest")
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout for a verification proof")
    if restore:
        result = _recover(package, pin, vault_only=vault_only)
    else:
        result = _compare(package, _handoff(package, _plan(package, pin)), pin)
    require(before == _provenance(), "Verifier changed during replay")
    return dict(**result, state="RESTORE_VERIFIED" if restore else "LOCAL_VERIFIED",
                checked_utc=now().isoformat(), research_authorized=False, verifier=before)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="Independent verification.json digest from the attempt log")
    parser.add_argument("--restore", action="store_true", help="Restore both packages from the verified research vault")
    parser.add_argument("--vault-only", action="store_true",
                        help="With --restore, read the plan and both packages entirely from the snapshot")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        explore_inputs.private_output(args.out)
        require(not args.out.resolve().is_relative_to(b.LAB / "recovery")
                and not args.out.exists() and not args.out.is_symlink(), "Choose a new proof outside recovery")
        result = verify(args.package, args.sha256, args.restore, vault_only=args.vault_only)
        record(args.out, result)
        print(json.dumps(dict(state=result["state"], sessions=result["comparison"]["sessions"],
                              resets=result["comparison"]["resets"], restored_files=result.get("restored_files", 0),
                              research_authorized=False)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, b.Failure) as exc:
        parser.exit(1, f"Comparison verification failed ({exc})\\n")
