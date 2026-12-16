import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import handoff_coverage as check


class CoverageTests(unittest.TestCase):
    def test_pending_partial_complete_and_mismatched(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(check.backup, "HOME", home))
        self.enterContext(patch.object(check.backup, "LAB", home/".quantlab"))
        folder = home/".quantlab/recovery/pin"
        folder.mkdir(mode=0o700, parents=True)
        def put(name, data):
            path = folder/name
            path.write_bytes(json.dumps(data).encode())
            path.chmod(0o600)
            return check.backup.sha(path.read_bytes())
        files = {name: put(name, {}) for name in ("batch-quality.json.gz", "cleaned-dataset.json")}
        pin = put("manifest.json", dict(handoff_version=1, research_authorized=False, files=files,
                                        checkpoint=dict(responses=3, source_sha256="a")))
        put("source-restore.json", dict(method="encrypted_snapshot_restore", backup_integrity="PASS",
                                        checkpoint=dict(responses=3, sha256="a")))
        inventory = dict(snapshot="s", authority={}, verified_ids=["s"])
        def status():
            inventory["research_checksum"] = check.backup.research_checksum(inventory)
            return check.coverage(folder, pin, inventory, "s")["state"]
        self.assertEqual(status(), "pending")
        for i, path in enumerate(folder.iterdir()):
            key = str(path.relative_to(home))
            inventory["authority"][key] = check.backup.sha(path.read_bytes())
            self.assertEqual(status(), "covered" if i == 3 else "pending")
        inventory["authority"][key] = "different"
        with self.assertRaisesRegex(ValueError, "Restored file"):
            status()
        put("cleaned-dataset.json", {"changed": True})
        with self.assertRaisesRegex(ValueError, "independent pin"):
            status()
