"""End-to-end private reference imports use invented data and no external service."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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

    def test_flow_total_requires_all_intervals_and_reports_reasons(self):
        from test_fund_flows import workbook

        self.source.write_bytes(workbook(("Jan 02, 2024", "20", "100"), ("Jan 03, 2024", "22", "105"),
                                         ("Jan 04, 2024", "20.50", "101"), ("Jan 08, 2024", "23", "103")))
        key = self.invoke("flows", "EEM", self.source)["snapshot"]
        base = ("flow-summary", key, "--start", "2024-01-03", "--end")
        complete = self.invoke(*base, "2024-01-04")
        self.assertEqual(complete["net_flow_usd"], "28.00")
        self.assertEqual(complete["excluded"], [])
        review = self.invoke("flow-review", key, "--baseline", "2024-01-02", "--through", "2024-01-08")
        self.assertEqual(review["estimated"], 2)
        self.assertEqual(review["expected_sessions"], 4)
        self.assertEqual(review["missing_sessions"], ["2024-01-05"])
        self.assertEqual(review["reasons"], {"session_gap": 1})
        partial = self.invoke(*base, "2024-01-08")
        self.assertIsNone(partial["net_flow_usd"])
        self.assertEqual(partial["estimated_intervals"], 2)
        self.assertEqual(partial["expected_intervals"], 4)
        self.assertEqual(partial["excluded"], [{"date": "2024-01-05", "reason": "missing_session"},
                                               {"date": "2024-01-08", "reason": "session_gap"}])

    def test_flow_review_replays_only_intact_issuer_snapshots(self):
        from test_fund_flows import workbook

        factors = self.invoke("factors", self.source)
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            self.invoke("flow-review", factors["snapshot"])
        self.assertIn("issuer flow", err.getvalue())
        self.source.write_bytes(workbook(("Jan 02, 2024", "20", "100"), ("Jan 03, 2024", "20", "200")))
        meta = self.invoke("flows", "EEM", self.source)
        result = self.invoke("flow-review", meta["snapshot"])
        self.assertEqual(result["snapshot"], meta["snapshot"])
        self.assertEqual(result["purpose"], "descriptive_only")
        self.assertEqual(result["withheld"], 1)
        self.assertEqual(result["findings"][0]["jumps"], ["shares_outstanding"])
        (self.home / "history" / "objects" / meta["source_sha256"]).write_bytes(b"replaced")
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            self.invoke("flow-review", meta["snapshot"])
        self.assertIn("hash mismatch", err.getvalue())

    def test_volatility_filename_and_calendar_diagnostics(self):
        data = b"DATE,CLOSE\n2024-01-02,20\n2024-01-04,21\n2024-01-15,18\n"
        for label in ("VVIX_History.csv", "VIX9D_History (1).csv", "VXO_History.csv"):
            with self.assertRaisesRegex(ValueError, "filename"):
                volatility.parse("VIX", data, filename=label)
        path = self.path / "VIX_History.csv"
        path.write_bytes(data)
        result = self.invoke("volatility", "VIX", path)
        self.assertEqual(result["first_missing"], "2024-01-03")
        self.assertEqual(result["xnys_extra"], 1)
        self.assertEqual(result["xnys_missing"], 7)
        self.assertFalse(self.home.exists())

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

    def test_existing_schema_one_replays_and_new_fields_are_versioned(self):
        from quantlab.codec import json_bytes
        from quantlab.history import _publish
        from test_treasury import feed, entry

        raw = feed(entry())
        rows = json_bytes(treasury.parse("curve", raw))
        meta = dict(schema=1, purpose="reference_only", kind="treasury", series="curve", source_url=None,
                    acquisition="local_import", observed_at_utc="2024-01-01T00:00:00+00:00",
                    source_sha256=digest(raw), normalized_sha256=digest(rows), first="2004-02-02",
                    last="2004-02-02", observations=1, units="annual_percentage_points", requested_year=2004)
        key, _ = _publish(self.home, "references", meta, [{"original": raw, "normalized": rows}])
        self.assertEqual(reference.replay(self.home, key)[0], meta)
        _, current = reference.capture(self.home, "treasury", "curve", raw, year=2004)
        self.assertEqual(current["schema"], 2)
        self.assertEqual(current["quoted_rows"]["par_10y_pct"], 1)
        self.assertEqual(reference.replay(self.home, key)[0], meta)

    def test_source_month_is_distinct_from_observation_and_import(self):
        raw = (b"This file was created by using the 202402 CRSP database.\n"
               b"The Tbill return is the simple daily rate\nTBill data.\n\n" + self.source.read_bytes())
        self.source.write_bytes(raw)
        result = self.invoke("factors", self.source)
        self.assertEqual(result["crsp_vintage"], "2024-02")
        self.assertEqual(result["model"], "FF3")
        self.assertEqual(result["last"], "2024-01-02")
        for month in (b"202312", b"209901", b"202413"):
            with self.assertRaises(ValueError):
                reference.capture(self.home, "factors", "US_daily", raw.replace(b"202402", month))

    def test_offline_replay_reparses_and_rejects_drift(self):
        meta = self.invoke("factors", self.source)
        with patch("quantlab.factors.read_daily", return_value=([{"date": "2024-01-03"}], None)):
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
            fetch.return_value = ("other", self.source.read_bytes())
            with self.assertRaisesRegex(ValueError, "endpoint"):
                reference.capture(self.home, "treasury", "curve", None, year=2004)
            with self.assertRaisesRegex(ValueError, "local source"):
                reference.capture(self.home, "flows", "EEM", None)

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
