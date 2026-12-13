"""End-to-end private reference imports use invented data and no external service."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from quantlab import cli, reference, treasury, volatility
from quantlab.codec import digest

_OHLC = b"DATE,OPEN,HIGH,LOW,CLOSE\n"


class VolatilityTests(unittest.TestCase):
    def test_sorted_levels_and_unavailable_open_high_low(self):
        rows = volatility.parse("VIX", b"\xef\xbb\xbf" + _OHLC +
                                b"1/4/2024,25,27,21,23\n01/02/2024,0,0,0,20.01\n2024-01-03,,,,18\n")
        self.assertEqual([r["close"] for r in rows], [20.01, 18, 23])
        self.assertEqual([r["open"] for r in rows], [None, None, 25])
        self.assertEqual(rows[2]["date"], "2024-01-04")
        self.assertEqual(volatility.parse("VVIX", b"DATE,VVIX\n01/02/2024,85\n")[0]["close"], 85)

    def test_rejects_mixed_series_dates_and_bad_bars(self):
        for data in (b"DATE,VVIX\n1/2/2024,3", _OHLC, b"<html>",
                     b"DATE,CLOSE\n01/02/2024,20\n2024-01-02,20",
                     b"DATE,CLOSE\n2024-01-06,20", b"DATE,CLOSE\n01/02/2024,NaN",
                     _OHLC + b"1/2/2024,10,20,12,15", _OHLC + b"1/2/2024,10,20,8,25",
                     _OHLC + b"1/2/2024,,20,12,15", _OHLC + b"1/2/2024,0,0,0,0"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                volatility.parse("VIX", data)
        with self.assertRaises(ValueError):
            volatility.parse("SPY", b"DATE,CLOSE\n1/2/2024,33")


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.home = self.path / "private"
        self.source = self.path / "example.csv"
        self.source.write_bytes(b",Mkt-RF,SMB,HML,RF\n20240102,1.5,-1,0.00,0.01\n")

    def invoke(self, *args):
        out = io.StringIO()
        with (patch.dict(os.environ, {"QL_HOME": str(self.home)}),
              patch("sys.argv", ["quantlab", "reference", *map(str, args)]), redirect_stdout(out)):
            cli.main()
        return json.loads(out.getvalue())

    def test_issuer_capture_has_counts_and_exact_replay(self):
        from test_fund_flows import workbook

        self.source.write_bytes(workbook(("Jan 02, 2024", "20", "100"), ("Jan 03, 2024", "22", "105")))
        meta = self.invoke("flows", "EEM", self.source)
        self.assertEqual(meta["flow_statuses"], {"first_session": 1, "estimated": 1})
        _, rows = reference.replay(self.home, meta["snapshot"])
        self.assertEqual(rows[-1]["net_flow_usd"], "110")

    def test_index_is_memory_only(self):
        self.source.write_bytes(b"DATE,CLOSE\n2024-01-02,20\n")
        result = self.invoke("volatility", "VIX", self.source)
        self.assertFalse(result["archived"])
        self.assertEqual(result["close_only"], 1)
        self.assertFalse(self.home.exists())

    def test_verify_original_and_detect_corruption(self):
        meta = self.invoke("factors", self.source)
        self.assertEqual(meta["source_sha256"], digest(self.source.read_bytes()))
        self.source.write_bytes(b"replaced")
        self.assertEqual(self.invoke("verify", meta["snapshot"]), dict(meta, replay="matched"))
        self.assertFalse((self.home / "runs").exists())
        for key in ("source_sha256", "normalized_sha256", "snapshot"):
            folder = "references" if key == "snapshot" else "objects"
            path = self.home / "history" / folder / meta[key]
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                reference.replay(self.home, meta["snapshot"])
            path.write_bytes(original)

    def test_offline_replay_reparses_and_rejects_drift(self):
        meta = self.invoke("factors", self.source)
        with patch("quantlab.factors.parse", return_value=[{"date": "2024-01-03"}]):
            with self.assertRaisesRegex(ValueError, "differs"):
                reference.replay(self.home, meta["snapshot"])

    def test_future_and_invalid_files_never_publish(self):
        for data in (self.source.read_bytes().replace(b"2024", b"2099"), b"bad"):
            with self.assertRaises(ValueError):
                reference.capture(self.home, "factors", "US_daily", data)
        self.assertFalse(self.home.exists())

    def test_treasury_source_and_year_boundaries(self):
        url = treasury.url("curve", 2004)
        self.source.write_bytes(b"sample XML")
        with (patch("quantlab.treasury.fetch", return_value=(url, self.source.read_bytes())) as fetch,
              patch("quantlab.treasury.parse", return_value=[{"date": "2004-01-02"}])):
            offline = self.invoke("treasury", "curve", "2004", "--file", self.source)
            fetch.assert_not_called()
            live = self.invoke("treasury", "curve", "2004")
            fetch.assert_called_once_with("curve", 2004)
            self.assertIsNone(offline["source_url"])
            self.assertEqual(live["source_url"], url)
            self.assertNotEqual(live["snapshot"], offline["snapshot"])
            self.invoke("verify", live["snapshot"])
            fetch.assert_called_once()
            with self.assertRaisesRegex(ValueError, "year"):
                reference.capture(self.home, "treasury", "curve", b"sample XML", year=2005)
            with self.assertRaisesRegex(ValueError, "endpoint"):
                reference.capture(self.home, "treasury", "curve", b"sample XML", year=2004, source_url="other")

    def test_exposures_on_verified_factors(self):
        dates = ("02", "03", "04", "05", "08", "09")
        self.source.write_text(",Mkt-RF,SMB,HML,RF\n" + "".join(
            f"202401{day},{i},{i*i},{i%2},0.01\n" for i, day in enumerate(dates)))
        meta = self.invoke("factors", self.source)
        self.source.write_text("date,total_return\n" + "".join(
            f"2024-01-{day},{i*.005+.0002}\n" for i, day in enumerate(dates)))
        result = self.invoke("exposures", meta["snapshot"], self.source)
        self.assertAlmostEqual(result["betas"]["Mkt-RF"], .5)
        self.assertAlmostEqual(result["alpha_daily"], .0001)
        self.assertEqual(result["returns_sha256"], digest(self.source.read_bytes()))

    def test_bad_total_returns(self):
        for row in ("", "20240102,.1", "2024-01-02,.1\n2024-01-02,.1",
                    "2024-01-02,NaN", "2024-01-02,1e999", "2024-01-02,-1.1",
                    "2024-01-02,1%", "2024-01-02,.1,.2"):
            with self.assertRaises(ValueError):
                reference._returns(("date,total_return\n" + row).encode())
