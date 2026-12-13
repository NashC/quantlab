"""Exercise database publication with synthetic, hash-addressed originals."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb
import historian as h


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dest = self.path / "output.duckdb"
        self.report = dict(backup_integrity="PASS",batches={},reservations_matched=0)
        self.enterContext(patch.object(h.shutil, "disk_usage")).return_value.free = 100 << 30

    def put(self, data, folder="objects"):
        b = json.dumps(data).encode()
        key = hashlib.sha256(b).hexdigest()
        (self.path / folder).mkdir(exist_ok=True)
        (self.path / folder / key).write_bytes(b)
        return key

    def capture(self, label, start, price, omitted=False):
        date = "2024-01-05"
        when = "2024-01-06T12:00:00Z"
        bars = [dict(date=start,open=price,high=price,low=price,close=price,volume=1,adjusted_close=price)]
        fund = dict(status="REVIEW", coverage=dict(missing_sessions=1), evidence={})
        raw = list(bars)
        if omitted:
            raw.append(dict(date=date,volume=0))
            fund["evidence"]["excluded_zero_volume"] = [date]
        cash = [dict(date=start,unadjustedValue=0.25,value=0.5,currency="USD",paymentDate=date)]
        endpoints = {"AAA-eod.json":raw,"AAA-div.json":cash,"AAA-splits.json":[]}
        files = {k:self.put(v) for k,v in endpoints.items()}
        sources = {k:dict(first=start,through=date,received=when,sha256=files[k],rows=len(v))
                   for k,v in endpoints.items()}
        files["receipt.json"] = self.put(dict(completed=when,files=sources,flags=[]))
        series = dict(AAA=dict(bars=bars,dividends=[dict(date=start,amount="0.25")],splits=[]))
        sha = self.put(dict(provider="EODHD", schema=2, funds=dict(AAA=fund),
                            normalized_sha256=self.put(series),
                            sources=[dict(symbols=["AAA"],files=files,volume_basis="test")]),"snapshots")
        self.report["batches"][label] = dict(snapshots=[sha])
        self.report["reservations_matched"] += 3

    def test_full_captures_with_empty_tables_and_omissions(self):
        self.capture("short","2024-01-03","99",True)
        self.capture("long","2024-01-02","100.0000000000000123")
        result = h.build(self.path,self.report,self.dest)
        self.assertEqual((result["prices"],result["excluded_quotes"],result["selected_prices"]),(2,1,1))
        with duckdb.connect(str(self.dest),read_only=True) as db:
            self.assertEqual(db.execute("SELECT batch FROM longest_capture").fetchone(),("short",))
            self.assertEqual(db.execute("SELECT research_authorized FROM selected_prices").fetchone(),(False,))
            self.assertEqual(str(db.execute("SELECT max(close_price) FROM prices").fetchone()[0]),"100.0000000000000123")
            self.assertEqual(db.execute("SELECT count(*) FROM selected_splits").fetchone(),(0,))
        self.assertEqual(self.dest.stat().st_mode & 0o777,0o600)
        with self.assertRaises(ValueError):
            h.build(self.path,self.report,self.dest)

    def test_corruption_and_unmatched_reservations(self):
        self.capture("short","2024-01-03","99")
        self.report["reservations_matched"]=4
        with self.assertRaises(ValueError):
            h.build(self.path,self.report,self.dest)
        self.assertFalse(self.dest.exists())
        next((self.path/"objects").iterdir()).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"Archive changed"):
            h.build(self.path,self.report,self.dest)

    def test_no_silent_precision_loss_or_capacity_overrun(self):
        with self.assertRaises(ValueError):
            h.number("0.00000000000000001")
        h.shutil.disk_usage.return_value.free = 50 << 30
        self.capture("short","2024-01-03","99")
        with self.assertRaisesRegex(ValueError,"50 GiB"):
            h.build(self.path,self.report,self.dest)
