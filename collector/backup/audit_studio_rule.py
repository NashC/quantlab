"""Restore a P60 browser result from a single research snapshot without the live library."""
import argparse
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_exploration import _checkpoint, b
from quantlab import explore_studio_rule, explore_batch, explore_studio
from quantlab.codec import digest
from quantlab.historian import require
from quantlab.lineage import _provenance


def recover(identifier, report_hash):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout")
    root = explore_studio.DEFAULT_ROOT
    checkpoint = _checkpoint()
    b.inventory("research", checkpoint)
    snapshot = checkpoint["snapshot"]

    def fetch(folder, key):
        path = root / folder / (explore_batch._key(key) + ".json")
        raw = b.restic("research", "dump", snapshot, str(path))
        require(digest(raw) == key, "Changed strategy receipt")
        return path, json.loads(raw)

    first, receipt = fetch("studio-rule", identifier)
    second, frozen = fetch("studio-rule", receipt["plan_sha256"])
    policy = frozen["policy"]
    require(policy["schema"] == 2, "Expected a browser strategy")
    pin = root / "pins" / explore_batch._key(policy["bundle_sha256"])
    page = first.with_suffix(".html")
    paths = [first, second, pin, page]
    listing = b.restic("research", "ls", "--json", "--recursive", snapshot, *map(str, paths))
    size = 0
    for line in listing.splitlines():
        item = json.loads(line)
        if item.get("struct_type") == "snapshot" or item.get("type") == "dir":
            continue
        require(item.get("type") == "file", "Unexpected strategy evidence")
        size += item["size"]
    require(0 < size < shutil.disk_usage(b.BASE).free - b.GIB, "Check strategy restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="strategy-restore-") as temp:
        args = [arg for path in paths for arg in ("--include", str(path))]
        b.restic("research", "restore", snapshot, "--target", temp, "--verify", *args)
        restored = Path(temp) / root.relative_to("/")
        require(restored.resolve() == restored, "Invalid restored path")
        packet = explore_studio_rule.replay(restored, identifier)
        saved = (restored / "studio-rule" / page.name).read_bytes()
        require(digest(saved) == report_hash and saved == explore_studio_rule.render(packet).encode(),
                "Changed strategy report")
    require(before == _provenance() and checkpoint == _checkpoint(), "Recovery inputs changed")
    return dict(state="RESTORE_VERIFIED", snapshot=snapshot, result_sha256=identifier,
                report_sha256=report_hash, bytes=size, qualification_sha256=policy["qualification_sha256"],
                research_authorized=False)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_exploration import _checkpoint, b
from quantlab import explore_studio_rule, explore_batch, explore_studio
from quantlab.codec import digest
from quantlab.historian import require
from quantlab.lineage import _provenance


def recover(identifier, report_hash):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout")
    root = explore_studio.DEFAULT_ROOT
    checkpoint = _checkpoint()
    b.inventory("research", checkpoint)
    snapshot = checkpoint["snapshot"]

    def fetch(folder, key):
        path = root / folder / (explore_batch._key(key) + ".json")
        raw = b.restic("research", "dump", snapshot, str(path))
        require(digest(raw) == key, "Changed strategy receipt")
        return path, json.loads(raw)

    first, receipt = fetch("studio-rule", identifier)
    second, frozen = fetch("studio-rule", receipt["plan_sha256"])
    policy = frozen["policy"]
    require(policy["schema"] == 2, "Expected a browser strategy")
    pin = root / "pins" / explore_batch._key(policy["bundle_sha256"])
    page = first.with_suffix(".html")
    paths = [first, second, pin, page]
    listing = b.restic("research", "ls", "--json", "--recursive", snapshot, *map(str, paths))
    size = 0
    for line in listing.splitlines():
        item = json.loads(line)
        if item.get("struct_type") == "snapshot" or item.get("type") == "dir":
            continue
        require(item.get("type") == "file", "Unexpected strategy evidence")
        size += item["size"]
    require(0 < size < shutil.disk_usage(b.BASE).free - b.GIB, "Check strategy restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="strategy-restore-") as temp:
        args = [arg for path in paths for arg in ("--include", str(path))]
        b.restic("research", "restore", snapshot, "--target", temp, "--verify", *args)
        restored = Path(temp) / root.relative_to("/")
        require(restored.resolve() == restored, "Invalid restored path")
        result = explore_batch.reopen(restored, identifier)
        from quantlab import explore_inputs, explore_audit
        dataset, _ = explore_inputs.read_bundle(restored / "pins" / pin.name, frozen["handoff_sha256"])
        explore_audit.audit_batch(dataset, result[2])
        if preflight is not None:
            from quantlab import panel_check
            evidence = panel_check.check(result[1], restored / "pins" / pin.name, frozen["handoff_sha256"])
            proof = panel_check.verify_handoff(evidence, result)
            require(proof["preflight_sha256"] == preflight, "Changed eligibility evidence")
        require(digest(batch_report.render(*result).encode()) == report_hash, "Changed batch report")
    require(before == _provenance() and checkpoint == _checkpoint(), "Recovery inputs changed")
    return dict(state="RESTORE_VERIFIED", snapshot=snapshot, batch=identifier, report_sha256=report_hash,
                runs=runs, bytes=size, preflight_sha256=preflight, research_authorized=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--report-sha256", required=True)
    options = parser.parse_args()
    print(json.dumps(recover(options.sha256, options.report_sha256)))
