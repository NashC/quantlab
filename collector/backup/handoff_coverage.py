"""Check the private P16 bundle against the restored research inventory without vault access."""
import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import backup
from quantlab import historian as h, historian_window as window


def coverage(folder, expected, inventory, snapshot):
    root = backup.LAB / "recovery"
    h.require(folder.parent == root and folder.resolve() == folder and not folder.stat().st_mode & 0o077,
              "Expected a private recovery bundle")
    h.require(inventory["research_checksum"] == backup.research_checksum(inventory)
              and inventory["snapshot"] == snapshot and snapshot in inventory["verified_ids"],
              "Research inventory is stale or inconsistent")
    names = ("manifest.json", "source-restore.json", "batch-quality.json.gz", "cleaned-dataset.json")
    hashes = {}
    for name in names:
        path = folder / name
        h.require(path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077,
                  "Expected private handoff files")
        hashes[name] = backup.sha(path.read_bytes())
    manifest = window.read_json(folder / names[0])
    proof = window.read_json(folder / names[1])
    h.require(hashes["manifest.json"] == expected and manifest["handoff_version"] == 1
              and manifest["research_authorized"] is False
              and manifest["files"] == {name: hashes[name] for name in names[2:]},
              "Handoff differs from independent pin")
    checkpoint = manifest["checkpoint"]
    h.require(proof["method"] == "encrypted_snapshot_restore" and proof["backup_integrity"] == "PASS"
              and proof["checkpoint"] == dict(responses=checkpoint["responses"], sha256=checkpoint["source_sha256"]),
              "Source restore proof disagrees with handoff")
    found = 0
    for name in names:
        key = str((folder / name).relative_to(backup.HOME))
        if key in inventory["authority"]:
            h.require(inventory["authority"][key] == hashes[name], "Restored file hash differs")
            found += 1
    return dict(state="covered" if found == len(names) else "pending", files_matched=found,
                files_required=len(names), responses=checkpoint["responses"], research_authorized=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("manifest_sha256")
    args = parser.parse_args()
    try:
        snapshot = h._backup_status(h.HOME, h.now())["research"]["snapshot"]
        result = coverage(args.folder, args.manifest_sha256, window.read_json(backup.BASE/"research.json"), snapshot)
        print(json.dumps(result))
        sys.exit(0 if result["state"] == "covered" else 2)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(1, f"Could not establish backup coverage ({exc})\n")
