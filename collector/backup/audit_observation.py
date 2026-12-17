"""Preserve both synthetic P21 rehearsals and replay them from one retained research snapshot."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_exploration import _checkpoint, _restore_size, b
from quantlab import explore_inputs, explore_observation as exercise, explore_variants, observation_report
from quantlab.codec import digest, json_bytes
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.records import _sync, record


def package_path(keys):
    require(set(keys) == {"momentum", "volatility"} and len(set(keys.values())) == 2
            and all(explore_variants._HASH.fullmatch(k) for k in keys.values()), "Expected two result digests")
    return b.LAB / "recovery" / ("p21-" + digest(json_bytes(keys)))


def verify(folder, keys):
    explore_variants._folder(folder)
    inventory = {}
    reports = {}
    for rule, key in keys.items():
        body = exercise.replay(folder, key)
        require(body["rule"] == rule, "Wrong rehearsal for the requested rule")
        for sha in (key, body["plan_sha256"], body["deliveries_sha256"]):
            inventory[sha + ".json"] = sha
        reports[rule] = dict(result_sha256=key, report_sha256=digest(observation_report.render(body).encode()),
                             cases={name: dict(review=c["review"], decisions=len(c["decisions"]),
                                              pending=c["pending"], ledger_sha256=digest(json_bytes(c["account"])))
                                    for name, c in body["cases"].items()})
    require(len(inventory) == 6 and b.manifest(folder, [folder]) == inventory,
            "Unexpected rehearsal inventory")
    return dict(files=len(inventory), inventory_sha256=digest(json_bytes(inventory)), reports=reports)


def prepare(sources, keys):
    package = package_path(keys)
    explore_variants._folder(package.parent, create=True)
    require(package.resolve() == package, "Unexpected recovery path")
    with TemporaryDirectory(dir=b.BASE) as tmp:
        stage = Path(tmp) / "package"
        stage.mkdir(mode=0o700)
        for rule, key in keys.items():
            folder = explore_variants._folder(sources[rule])
            for obj in exercise.documents(folder, key):
                record(stage / (digest(json_bytes(obj)) + ".json"), obj)
        proof = verify(stage, keys)
        # Publish a complete directory between backup passes. No mutable staging
        # files belong in the protected inventory.
        with (b.BASE / "backup.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if package.exists():
                require(package.resolve() == package and b.manifest(package, [package]) == b.manifest(stage, [stage]),
                        "Existing recovery package differs")
            else:
                stage.rename(package)
                _sync(package.parent)
    return dict(state="PREPARED", **proof)


def restore(keys):
    package = package_path(keys)
    checkpoint = _checkpoint()
    prefix = str(package.relative_to(b.HOME)) + "/"
    protected = {k: h for k, h in checkpoint["authority"].items() if k.startswith(prefix)}
    require(len(protected) == 6 and all(protected.get(prefix + key + ".json") == key for key in keys.values())
            and all(k == prefix + h + ".json" and explore_variants._HASH.fullmatch(h) for k, h in protected.items()),
            "Verified snapshot does not cover the exact rehearsal package")
    snapshot = checkpoint["snapshot"]
    b.inventory("research", checkpoint)
    size = _restore_size(snapshot, [package], protected)
    require(0 < size <= 16 << 20 and shutil.disk_usage(b.BASE).free > size + b.GIB, "Unsafe restore size")
    with TemporaryDirectory(dir=b.BASE) as tmp:
        b.restic("research", "restore", snapshot, "--verify", "--target", tmp, "--include", str(package))
        home = Path(tmp) / b.HOME.relative_to("/")
        root = home / package.relative_to(b.HOME)
        require(root.resolve() == root and b.manifest(home, [root]) == protected, "Restored inventory differs")
        proof = verify(root, keys)
        require(b.manifest(home, [root]) == protected, "Restored inputs changed during replay")
    require(checkpoint == _checkpoint(), "Research checkpoint changed during replay")
    return dict(state="RESTORE_VERIFIED", snapshot=snapshot, snapshot_restored=checkpoint["restored"], **proof)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--momentum", required=True, help="Original momentum result SHA-256")
    parser.add_argument("--volatility", required=True, help="Original volatility result SHA-256")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, nargs=2, metavar=("MOMENTUM_DIR", "VOLATILITY_DIR"))
    mode.add_argument("--restore", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = explore_inputs.private_output(args.out)
    require(not out.exists() and not out.is_symlink() and not out.resolve().is_relative_to(b.LAB)
            and not any((p / ".git").exists() for p in out.resolve().parents), "Choose a new private proof path")
    keys = dict(momentum=args.momentum, volatility=args.volatility)
    before = _provenance()
    require(not before["dirty"], "Use a clean verifier checkout")
    proof = restore(keys) if args.restore else prepare(dict(zip(keys, args.prepare, strict=True)), keys)
    require(_provenance() == before, "Verifier changed during recovery")
    record(out, dict(proof, checked_utc=now().isoformat(), verifier=before, mode="SYNTHETIC_REHEARSAL",
                     research_authorized=False, prospective_approved=False, trading_enabled=False))
    print(proof["state"], proof["files"], "files")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, b.Failure) as exc:
        sys.exit(f"P21 recovery failed ({exc})")
