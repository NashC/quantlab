"""Prepare or independently replay one P18 packet through the existing research backup."""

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
from quantlab import explore_inputs, explore_studies as batch, explore_variants as variants
from quantlab.codec import digest, json_bytes
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.records import record, _sync


def paths(root, key):
    """Only files named by the externally anchored packet belong to this recovery set."""
    folder = variants._folder(root / "studies")
    packet = batch._get(folder, key)
    screen = batch._get(folder, packet["readiness_sha256"])
    names = {Path("studies") / (sha + ".json") for sha in (key, packet["readiness_sha256"])}
    for item in packet["results"].values():
        require(variants._HASH.fullmatch(item["id"]), "Invalid receipt ID")
        names.add(Path("runs") / (item["id"] + ".json"))
    for row in screen["studies"].values():
        pin = row["bundle_sha256"]
        if pin is not None:
            require(variants._HASH.fullmatch(pin), "Invalid pin")
            names.update(Path("pins") / pin / name for name in ("manifest.json", "dataset.json", "quality.json.gz"))
    return names


def prepare(root, package, key):
    root = variants._folder(root)
    names = paths(root, key)
    if not package.exists():
        with TemporaryDirectory(dir=b.BASE) as tmp:
            stage = Path(tmp) / "library"
            stage.mkdir(mode=0o700)
            (stage / "pins").mkdir(mode=0o700)
            for name in sorted(names):
                source = root / name
                require(source.resolve() == source, "Unexpected link in source")
                data = explore_inputs._read(source, 128 << 20)
                target = stage / name
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    os.fchmod(stream.fileno(), 0o600)
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                _sync(target.parent)
            result = batch.replay(stage, stage / "studies", key)
            stage.rename(package)
            _sync(package.parent)
    else:
        result = batch.replay(variants._folder(package), package / "studies", key)
    require(set(b.manifest(package, [package])) == {str(p) for p in names}, "Unexpected recovery package contents")
    return dict(state="PREPARED", files=len(names), comparisons=len(result["results"]))


def restore(package, key):
    checkpoint = _checkpoint()
    prefix = str(package.relative_to(b.HOME)) + "/"
    protected = {name: sha for name, sha in checkpoint["authority"].items() if name.startswith(prefix)}
    require(protected.get(prefix + "studies/" + key + ".json") == key, "Packet not in verified research vault yet")
    b.inventory("research", checkpoint)
    size = _restore_size(checkpoint["snapshot"], [package], protected)
    require(shutil.disk_usage(b.BASE).free > size + b.GIB, "Insufficient restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="studies-restore-") as target:
        b.restic("research", "restore", checkpoint["snapshot"], "--verify", "--target", target,
                 "--include", str(package))
        home = Path(target) / b.HOME.relative_to("/")
        root = home / package.relative_to(b.HOME)
        require(root.resolve() == root and b.manifest(home, [root]) == protected,
                "Restored files differ from the verified inventory")
        require(set(protected) == {prefix + str(name) for name in paths(root, key)}, "Unexpected restored files")
        result = batch.replay(root, root / "studies", key)
        require(b.manifest(home, [root]) == protected, "Restored files changed during replay")
    require(checkpoint == _checkpoint(), "Research checkpoint changed during replay")
    return dict(state="RESTORE_VERIFIED", snapshot=checkpoint["snapshot"], files=len(protected),
                comparisons=len(result["results"]), independent_accounts=2 * len(result["results"]),
                inventory_sha256=digest(json_bytes(protected)),
                results={k: row["result_sha256"] for k, row in result["results"].items()})


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, metavar="LIBRARY")
    mode.add_argument("--restore", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    key = args.sha256
    require(variants._HASH.fullmatch(key), "Invalid packet digest")
    base = variants._folder(b.LAB / "recovery", create=True)
    package = base / ("p18-" + key)
    require(package.resolve() == package, "Unexpected recovery path")
    out = explore_inputs.private_output(args.out)
    require(not out.resolve().is_relative_to(base) and not out.exists() and not out.is_symlink(),
            "Choose a new proof outside recovery")
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout")
    proof = restore(package, key) if args.restore else prepare(args.prepare, package, key)
    require(_provenance() == before, "Verifier changed during replay")
    record(out, dict(**proof, checked_utc=now().isoformat(), packet_sha256=key, verifier=before,
                     research_authorized=False))
    print(proof["state"], proof["files"], "files,", proof["comparisons"], "comparisons")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, b.Failure) as exc:
        sys.exit(f"P18 recovery failed ({exc})")
