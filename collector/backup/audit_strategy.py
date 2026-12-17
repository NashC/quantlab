"""Recover a P19 trial or P20 comparison by its original result digest from one verified research snapshot."""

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


def _fetch(snapshot, key, folder="strategies"):
    # The plans and results are in the research snapshot but outside the protected
    # P18 directory. Authenticate each one before following the next pointer.
    require(folder in {"strategies", "robustness"}, "Unknown trial directory")
    path = b.LAB / "history/exploration-p17" / folder / (_key(key) + ".json")
    size = _restore_size(snapshot, [path], {str(path.relative_to(b.HOME)): key})
    require(0 < size <= 64 << 20, "Unexpected strategy file size")
    raw = b.restic("research", "dump", snapshot, str(path))
    require(len(raw) == size and digest(raw) == key, "Recovered strategy file checksum mismatch")
    value = json.loads(raw)
    require(json_bytes(value) == raw, "Noncanonical strategy file")
    return value


def _trial_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id)
    plan = _key(receipt["plan_sha256"])
    frozen = _fetch(snapshot, plan)
    packet = _key(frozen["policy"]["source_sha256"])
    require(receipt["result"]["source_sha256"] == packet, "Strategy and plan name different sources")
    files[("strategies", result_id)] = receipt
    files[("strategies", plan)] = frozen
    return packet, plan, frozen


def _comparison_files(snapshot, result_id, files):
    result = _fetch(snapshot, result_id, "robustness")
    plan_id = _key(result["plan_sha256"])
    plan = _fetch(snapshot, plan_id, "robustness")
    files[("robustness", result_id)] = result
    files[("robustness", plan_id)] = plan
    packet = _key(plan["source_sha256"])
    rules = result["result"]["rules"]
    require(set(rules) == {"momentum", "volatility"} and result["result"]["source_sha256"] == packet
            and rules["momentum"]["trial_sha256"] == plan["momentum_sha256"],
            "Unexpected comparison links")
    for rule, group in rules.items():
        source, key, frozen = _trial_files(snapshot, _key(group["trial_sha256"]), files)
        require(source == packet and frozen["policy"]["rule"] == rule
                and (rule != "volatility" or key == plan["volatility_plan_sha256"]),
                "Trial differs from comparison plan")
    require(len(files) == 6, "Expected three distinct results and three distinct plans")
    return packet, plan_id, plan


def _comparison_proof(root, key):
    from quantlab import explore_robustness, robust_report

    packet, volatility = explore_robustness.replay(root, key)
    body = packet["result"]
    ledgers = {name: {r["key"]: r["ledger_sha256"] for r in group["rows"]}
               for name, group in body["rules"].items()}
    return dict(comparisons=sum(map(len, ledgers.values())), ledger_sha256=ledgers,
                trial_sha256={k: group["trial_sha256"] for k, group in body["rules"].items()},
                report_sha256=digest(robust_report.render(body).encode()),
                volatility_report_sha256=digest(strategy_report.render(volatility["result"]).encode()),
                folds=len(volatility["result"]["folds"]), sessions=len(volatility["result"]["ledgers"]["strategy"]))


def restore(key, *, robustness=False):
    _key(key)
    checkpoint = _checkpoint()
    b.inventory("research", checkpoint)
    snapshot = checkpoint["snapshot"]
    files = {}
    collect = _comparison_files if robustness else _trial_files
    packet, plan, frozen = collect(snapshot, key, files)
    package = b.LAB / "recovery" / ("p18-" + packet)
    prefix = str(package.relative_to(b.HOME)) + "/"
    protected = {k: h for k, h in checkpoint["authority"].items() if k.startswith(prefix)}
    require(protected.get(prefix + "studies/" + packet + ".json") == packet,
            "Missing protected source packet in the same snapshot")
    size = _restore_size(snapshot, [package], protected)
    require(shutil.disk_usage(b.BASE).free > size + sum(len(json_bytes(v)) for v in files.values()) + b.GIB,
            "Insufficient restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="strategy-restore-") as target:
        b.restic("research", "restore", snapshot, "--verify", "--target", target, "--include", str(package))
        home = Path(target) / b.HOME.relative_to("/")
        root = home / package.relative_to(b.HOME)
        require(root.resolve() == root and b.manifest(home, [root]) == protected,
                "Source files differ from the protected inventory")
        require(set(protected) == {prefix + str(p) for p in paths(root, packet)}, "Unexpected source files")
        inventory = {str(Path(k).relative_to(prefix)): h for k, h in protected.items()}
        for (directory, sha), value in files.items():
            relative = f"{directory}/{sha}.json"
            record(root / relative, value)
            inventory[relative] = sha
        if robustness:
            details = _comparison_proof(root, key)
        else:
            plan_id, result = explore_strategy.replay(root, root / "strategies", key)
            require(plan_id == plan, "Restored strategy plan changed")
            details = dict(rule=result["rule"], decisions=len(result["decisions"]), folds=len(result["folds"]),
                           sessions=len(result["ledgers"]["strategy"]),
                           report_sha256=digest(strategy_report.render(result).encode()),
                           ledger_sha256={k: digest(json_bytes(v)) for k, v in result["ledgers"].items()})
        require(b.manifest(root, [root]) == inventory, "Restored inputs changed during replay")
    require(_checkpoint() == checkpoint, "Research snapshot changed during verification")
    return dict(state="RESTORE_VERIFIED", snapshot=snapshot, snapshot_restored=checkpoint["restored"],
                files=len(inventory), inventory_sha256=digest(json_bytes(inventory)), result_sha256=key,
                plan_sha256=plan, packet_sha256=packet, original_revision=frozen["creator"]["commit"], **details)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", required=True, help="Original result SHA-256")
    parser.add_argument("--robustness", action="store_true", help="Verify a P20 result and both linked trials")
    parser.add_argument("--out", type=Path, required=True, help="New private proof file outside the library")
    args = parser.parse_args()
    out = explore_inputs.private_output(args.out)
    require(not out.resolve().is_relative_to(b.LAB) and not out.exists() and not out.is_symlink()
            and not any((p / ".git").exists() for p in out.resolve().parents),
            "Choose a new proof path outside Git and the library")
    before = _provenance()
    require(not before["dirty"], "Use a clean verifier checkout")
    proof = restore(args.sha256, robustness=args.robustness)
    require(_provenance() == before, "Verifier changed during recovery")
    record(out, dict(proof, checked_utc=now().isoformat(), verifier=before, research_authorized=False))
    print(proof["state"], proof["files"], "files,", proof["sessions"], "sessions per account")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, b.Failure) as exc:
        sys.exit(f"Strategy recovery failed ({exc})")
