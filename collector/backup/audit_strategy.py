"""Recover a P19 trial by its original result digest from one verified research snapshot."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_exploration import _checkpoint, _restore_size, b
from audit_studies import paths
from quantlab import explore_inputs, explore_strategy, explore_variants, strategy_report
from quantlab.codec import digest, json_bytes
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.records import record


def _key(value):
    require(isinstance(value, str) and explore_variants._HASH.fullmatch(value), "Invalid recovery digest")
    return value


def _fetch(snapshot, key):
    # These two files are in the research snapshot but outside the protected
    # P18 directory. Authenticate each one before following the next pointer.
    path = b.LAB / "history/exploration-p17/strategies" / (_key(key) + ".json")
    size = _restore_size(snapshot, [path], {str(path.relative_to(b.HOME)): key})
    require(0 < size <= 64 << 20, "Unexpected strategy file size")
    raw = b.restic("research", "dump", snapshot, str(path))
    require(len(raw) == size and digest(raw) == key, "Recovered strategy file checksum mismatch")
    value = json.loads(raw)
    require(json_bytes(value) == raw, "Noncanonical strategy file")
    return value


def restore(key):
    _key(key)
    checkpoint = _checkpoint()
    b.inventory("research", checkpoint)
    snapshot = checkpoint["snapshot"]
    receipt = _fetch(snapshot, key)
    plan = _key(receipt["plan_sha256"])
    frozen = _fetch(snapshot, plan)
    packet = _key(frozen["policy"]["source_sha256"])
    require(receipt["result"]["source_sha256"] == packet, "Strategy and plan name different sources")
    package = b.LAB / "recovery" / ("p18-" + packet)
    prefix = str(package.relative_to(b.HOME)) + "/"
    protected = {k: h for k, h in checkpoint["authority"].items() if k.startswith(prefix)}
    require(protected.get(prefix + "studies/" + packet + ".json") == packet,
            "Missing protected source packet in the same snapshot")
    size = _restore_size(snapshot, [package], protected)
    require(shutil.disk_usage(b.BASE).free > size + len(json_bytes(receipt)) + len(json_bytes(frozen)) + b.GIB,
            "Insufficient restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="strategy-restore-") as target:
        b.restic("research", "restore", snapshot, "--verify", "--target", target, "--include", str(package))
        home = Path(target) / b.HOME.relative_to("/")
        root = home / package.relative_to(b.HOME)
        require(root.resolve() == root and b.manifest(home, [root]) == protected,
                "Source files differ from the protected inventory")
        require(set(protected) == {prefix + str(p) for p in paths(root, packet)}, "Unexpected source files")
        folder = root / "strategies"
        folder.mkdir(mode=0o700)
        for sha, value in ((key, receipt), (plan, frozen)):
            record(folder / (sha + ".json"), value)
        inventory = {str(Path(k).relative_to(prefix)): h for k, h in protected.items()}
        inventory.update({"strategies/" + k + ".json": k for k in (plan, key)})
        plan_id, result = explore_strategy.replay(root, folder, key)
        require(plan_id == plan and b.manifest(root, [root]) == inventory, "Restored inputs changed during replay")
        # Only trusted checkout code executes. Rebuild HTML from verified data.
        page_digest = digest(strategy_report.render(result).encode())
    require(_checkpoint() == checkpoint, "Research snapshot changed during verification")
    return dict(state="RESTORE_VERIFIED", snapshot=snapshot, snapshot_restored=checkpoint["restored"],
                files=len(inventory), inventory_sha256=digest(json_bytes(inventory)), result_sha256=key,
                plan_sha256=plan, packet_sha256=packet, original_revision=frozen["creator"]["commit"],
                rule=result["rule"], decisions=len(result["decisions"]), folds=len(result["folds"]),
                sessions=len(result["ledgers"]["strategy"]), report_sha256=page_digest,
                ledger_sha256={k: digest(json_bytes(v)) for k, v in result["ledgers"].items()})


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", required=True, help="Original P19 result SHA-256")
    parser.add_argument("--out", type=Path, required=True, help="New private proof file outside the library")
    args = parser.parse_args()
    out = explore_inputs.private_output(args.out)
    require(not out.resolve().is_relative_to(b.LAB) and not out.exists() and not out.is_symlink()
            and not any((p / ".git").exists() for p in out.resolve().parents),
            "Choose a new proof path outside Git and the library")
    before = _provenance()
    require(not before["dirty"], "Use a clean verifier checkout")
    proof = restore(args.sha256)
    require(_provenance() == before, "Verifier changed during recovery")
    record(out, dict(proof, checked_utc=now().isoformat(), verifier=before, research_authorized=False))
    print(proof["state"], proof["files"], "files,", proof["sessions"], "sessions per account")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, b.Failure) as exc:
        sys.exit(f"P19 recovery failed ({exc})")
