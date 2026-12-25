import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quantlab.gold_workspace import refresh


class Workspace(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.studio=SimpleNamespace(gold_workspace=self.root,gold_folder=None,gold_readiness=None)

    def publish(self,n,tag='v1',wrong=False):
        path=self.root/'inventory.json'
        raw=json.dumps(dict(checkpoint=dict(responses=n,sha256=tag),cutoff="2020-12-31",
            jobs=dict(eod=n),common_stock_eod_inventory={})).encode()
        path.write_bytes(raw)
        (self.root/'sources.json').write_text(json.dumps(dict(inventory=str(path),verified=".",
            sha256="bad" if wrong else hashlib.sha256(raw).hexdigest())))

    @patch("quantlab.gold_workspace.build",side_effect=lambda *args:dict(generated="now",evidence="test"))
    def test_approved_updates_only(self,build):
        self.publish(1)
        first=refresh(self.studio)
        self.assertIs(first,refresh(self.studio))
        self.publish(2,wrong=True)
        with self.assertRaises(ValueError):
            refresh(self.studio)
        self.publish(2,"v2")
        updated=refresh(self.studio)
        self.assertIn(b'"history": [[1, 1], [2, 2]]',updated["/coverage-report.js"][0])
        for n in (1,2):
            self.publish(n,"conflict")
            with self.assertRaises(ValueError):
                refresh(self.studio)
