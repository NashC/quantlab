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
        raw=json.dumps(dict(checkpoint=dict(responses=n,sha256=hashlib.sha256(tag.encode()).hexdigest()),cutoff="2020-12-31",
            jobs=dict(eod=n,active=0,delisted=0,exchanges=0,div=0,splits=0),
            calendar_repair_months=0,calendar_unresolved_months=0,
            eod_reserved_to_received_ms=dict(median=1,p95=2),
            common_stock_eod_inventory={k:dict(listings=1,held=0,received=1,missing=0)
                for k in ("active","delisted")})).encode()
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

    def test_staging_is_not_a_delivery(self):
        import gzip
        from quantlab.gold_workspace import delivery_history
        for n in (10,20):
            folder=self.root/str(n)
            folder.mkdir()
            cp=dict(responses=n,sha256="a"*64)
            body=gzip.compress(json.dumps(dict(checkpoint=cp,
                us=[["US","AAA",1,"US ETFs","active",["2020-01-02"]]])).encode())
            (folder/"verified.json").write_text(json.dumps(cp))
            (folder/"signals.json.gz").write_bytes(body)
            (folder/"payload.sha256").write_text(hashlib.sha256(body).hexdigest())
        tip=(self.root/"10"/"verified.json").read_bytes()
        self.assertEqual(delivery_history(self.root,tip),[[10,1,1]])
        (self.root/"10"/"signals.json.gz").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            delivery_history(self.root,tip)

    def test_duplicate_signal_month_rejected(self):
        import gzip
        from quantlab.gold_workspace import delivery_history
        directory=self.root/'10'
        directory.mkdir()
        cp=dict(responses=10,sha256='a'*64)
        blob=gzip.compress(json.dumps(dict(checkpoint=cp,us=[
            ['US','AAA',1,'US ETFs','active',['2019-01-02','2019-01-03']]])).encode())
        (directory/'verified.json').write_text(json.dumps(cp))
        (directory/'signals.json.gz').write_bytes(blob)
        (directory/'payload.sha256').write_text(hashlib.sha256(blob).hexdigest())
        with self.assertRaises(ValueError):
            delivery_history(self.root,json.dumps(cp))
