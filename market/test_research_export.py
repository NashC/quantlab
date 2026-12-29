"""The optional market environment preserves every decimal string and null."""

import tempfile
import unittest
from pathlib import Path

import duckdb
from research_export import export


class ExportTests(unittest.TestCase):
    def test_lossless_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "research.parquet")
            opening = dict(dataset_sha256="a" * 64, symbol="BIL", date="2025-01-02", close="100",
                           adjusted_close="99.123456789", cash=None, split=None, total_return=None,
                           total_index="1")
            rows = [opening, dict(opening, date="2025-01-03", cash="0.1", split="1", total_return="0.001",
                                  total_index="1.001" + "0" * 44)]
            export(rows, path)
            with duckdb.connect(":memory:") as db:
                result = db.read_parquet(path).order('"date"')
                self.assertEqual([dict(zip(result.columns, row)) for row in result.fetchall()], rows)

    def test_order_and_atomic_failure(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"result.parquet"
            row=dict(dataset_sha256="a"*64,symbol="B",date="2019-01-02",close="1",
                     adjusted_close="1",cash=None,split=None,total_return=None,total_index="1")
            export([row,dict(row,symbol="A")],path)
            original=path.read_bytes()
            with patch("research_export.os.replace",side_effect=OSError),self.assertRaises(OSError):
                export([row],path)
            self.assertEqual(list(path.parent.iterdir()),[path])
            self.assertEqual(path.read_bytes(),original)
