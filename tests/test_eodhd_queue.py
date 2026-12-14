"""Entirely local rehearsals with synthetic XNYS prices and no provider credentials."""

import json
import subprocess
import tempfile
import unittest
from argparse import Namespace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import eodhd_history as h, eodhd_queue as q
from quantlab.codec import digest, json_bytes
from quantlab.history_validation import cash_factor_comparison

SYMBOLS = ("XAR", "XHS")
END = date(2011, 9, 30)


class QueueTests(unittest.TestCase):
    def test_factor_comparison_requires_adjacent_cash_only_sessions(self):
        days = ["2023-06-16", "2023-06-20", "2023-06-22", "2023-06-23", "2023-06-26"]
        bars = [dict(date=d, close="100", adjusted_close="100") for d in days]
        bars[0].update(close="110", adjusted_close="108.9")
        panel = dict(bars=bars, dividends=[dict(date=d, amount="1") for d in days],
                     splits=[dict(date=days[3], ratio="2")])
        rows = cash_factor_comparison(panel)
        self.assertEqual(list(rows), [days[1], days[-1]])
        self.assertEqual(rows[days[1]]["prior_date"], days[0])
        self.assertEqual(rows[days[1]]["ex_close_bp"], "0")
        self.assertGreater(float(rows[days[1]]["prior_close_bp"]), 1)

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.clock = datetime(2011, 10, 1, 12, tzinfo=UTC)
        self.enterContext(patch.object(h, "now", side_effect=lambda: self.clock))
        self.remote = self.enterContext(patch.object(h, "_remote", side_effect=self.reply))

    def reply(self, request):
        _, _, symbol, kind, first, through = request.split()
        self.clock += timedelta(seconds=10)
        rows = []
        if kind == "eod":
            p = 100 + SYMBOLS.index(symbol)
            rows = [dict(date=day, symbol=symbol, open=p, high=p, low=p, close=p,
                         adjusted_close=p, volume=100) for day in (first, through)]
        raw = json_bytes(rows)
        return dict(status="ok", request=request, sha256=digest(raw), received=self.clock.isoformat(),
                    reserved=(self.clock - timedelta(seconds=1)).isoformat()), raw

    def test_offline_plan_pause_import_and_idempotent_resume(self):
        self.assertEqual(q.acquire(self.home, SYMBOLS, END)["remaining_endpoints"], 6)
        self.assertFalse(list(self.home.iterdir()))
        self.remote.assert_not_called()
        first = q.acquire(self.home, SYMBOLS, END, 4)
        self.assertEqual((first["imported"], first["remaining_endpoints"], first["calls_this_run"]), (1, 2, 4))
        self.assertEqual(first["funds"]["XHS"]["next_file"], "XHS-div.json")
        key = first["funds"]["XAR"]["snapshot"]
        final = q.acquire(self.home, SYMBOLS, END, 6)
        self.assertEqual((final["imported"], final["calls_this_run"], final["totals"]["bars"]), (2, 2, 4))
        self.assertEqual(final["funds"]["XAR"]["snapshot"], key)
        self.assertFalse(final["research_authorized"])
        for limit in (None, 4):
            report = q.acquire(self.home, SYMBOLS, END, limit)
            self.assertEqual(report["funds"], final["funds"])
            self.assertEqual(report["calls_this_run"], 0)
        self.assertEqual(self.remote.call_count, 6)
        self.assertEqual(len(list((self.home / "history/snapshots").iterdir())), 2)

    def test_resume_manual_receipt_after_interruption_before_import(self):
        spec = h.plan(date(2011, 9, 29), END, ["XHS"])
        h.process(self.home, "manual", spec, 3)
        self.remote.reset_mock()
        self.assertEqual(q.acquire(self.home, ["XHS"], END)["imported"], 0)
        report = q.acquire(self.home, ["XHS"], END, 1)
        self.assertEqual(report["funds"]["XHS"]["batch"], "manual")
        self.assertEqual(report["imported"], 1)
        self.remote.assert_not_called()
        (h._batch_path(self.home, "manual") / "delivery/XHS-div.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "differs"):
            q.acquire(self.home, SYMBOLS[1:], END, 1)
        self.remote.assert_not_called()

    def test_internal_gap_kept_for_review_without_bridging_returns(self):
        end = date(2011, 10, 5)
        self.clock = datetime(2011, 10, 6, 12, tzinfo=UTC)

        def partial(request):
            info, data = self.reply(request)
            if request.split()[3] == "eod":
                first, last = json.loads(data)
                first = dict(first, adjusted_close=99)
                data = json_bytes([first, dict(first, date="2011-09-30"),
                                   dict(last, date="2011-10-04"), last])
            if request.split()[3] == "div":
                day = "2011-10-03" if request.split()[2] == "XAR" else "2011-10-02"
                data = json_bytes([dict(date=day, currency="USD", unadjustedValue=0.1)])
            return dict(info, sha256=digest(data)), data

        self.remote.side_effect = partial
        first = q.acquire(self.home, ["XAR"], end, 1)
        self.assertIn("2011-10-03", str(first["funds"]["XAR"]["warnings"]))
        review = q.acquire(self.home, ["XAR"], end, 2)
        self.assertEqual(review["status"], "REVIEW")
        row = review["funds"]["XAR"]
        self.assertEqual(row["counts"]["returns_checked"], 2)
        self.assertCountEqual(row["flags"], [dict(date="2011-10-03", reason=reason)
                                             for reason in ("missing_session", "action_without_bar")])
        self.assertEqual(row["warnings"]["XAR-div.json"], ["Action on missing price date 2011-10-03"])
        self.assertEqual(row["coverage"]["missing_sessions"], 1)
        self.assertNotIn("cumulative_factor_drift", str(row["warnings"]))
        self.assertEqual(q.acquire(self.home, ["XAR"], end)["funds"]["XAR"], row)
        self.assertEqual(self.remote.call_count, 3)
        with self.assertRaisesRegex(ValueError, "Rejected XHS-div"):
            q.acquire(self.home, ["XHS"], end, 3)
        self.assertEqual(self.remote.call_count, 5)

        old = self.home / "legacy"
        spec = dict(h.plan(date(2011, 9, 29), end, ["XAR"]), schema=2)
        original = h.process(old, "old", spec, 3)
        self.assertIn("cumulative_factor_drift", str(original["receipt_warnings"]))
        self.assertEqual(original["warnings"], row["warnings"])
        self.remote.reset_mock()
        replay = q.acquire(old, ["XAR"], end, 3)
        self.assertEqual(replay["funds"]["XAR"]["warnings"], row["warnings"])
        self.assertEqual(h.process(old, "old")["receipt_sha256"], original["receipt_sha256"])
        self.remote.assert_not_called()

    def test_reject_short_or_non_session_archive_before_action_spend(self):
        self.clock = datetime(2011, 10, 6, 12, tzinfo=UTC)
        for symbol, days in (("XAR", ["2011-09-30", "2011-10-05"]),
                             ("XHS", ["2011-09-29", "2011-09-30", "2011-10-01", "2011-10-05"])):
            def bad(request):
                info, data = self.reply(request)
                data = json_bytes([dict(json.loads(data)[0], date=d) for d in days])
                return dict(info, sha256=digest(data)), data

            self.remote.side_effect = bad
            with self.assertRaisesRegex(ValueError, "Rejected"):
                q.acquire(self.home, [symbol], date(2011, 10, 5), 3)
        self.assertEqual(self.remote.call_count, 2)

    def test_flat_zero_volume_quotes_are_archived_only_and_never_mask_duplicates(self):
        end = date(2011, 10, 5)
        self.clock = datetime(2011, 10, 6, 12, tzinfo=UTC)

        def quotes(request):
            info, data = self.reply(request)
            if request.split()[3] == "eod":
                first, last = json.loads(data)
                quote = dict(first, date="2011-10-03", volume=0)
                rows = [first, dict(first, date="2011-09-30"), quote, dict(last, date="2011-10-04"), last]
                if request.split()[2] == "XHS":
                    rows.append(dict(quote, volume=1))
                data = json_bytes(rows)
            elif request.split()[3] == "div":
                data = json_bytes([dict(date="2011-10-03", currency="USD", unadjustedValue=0.02)])
            return dict(info, sha256=digest(data)), data

        self.remote.side_effect = quotes
        report = q.acquire(self.home, ["XAR"], end, 3)
        row = report["funds"]["XAR"]
        self.assertEqual(row["excluded_zero_volume"], ["2011-10-03"])
        self.assertEqual((row["counts"]["bars"], row["counts"]["returns_checked"]), (4, 2))
        self.assertEqual(row["quality"], "REVIEW")
        self.assertEqual(row["counts"]["dividends"], 1)
        self.assertIn("Action on excluded zero-volume date 2011-10-03", row["warnings"]["XAR-div.json"])
        self.assertIn(dict(date="2011-10-03", reason="action_without_bar"), row["flags"])
        raw = h._batch_path(self.home, row["batch"]) / "delivery/XAR-eod.json"
        self.assertEqual(json.loads(raw.read_bytes())[2]["volume"], 0)
        with self.assertRaisesRegex(ValueError, "Rejected"):
            q.acquire(self.home, ["XHS"], end, 3)
        self.assertEqual(self.remote.call_count, 4)

    def test_budget_stop_and_failed_run_back_up_before_return(self):
        self.remote.side_effect = None
        self.remote.return_value = (dict(available=0, protected=16), None)
        home = self.home / ".quantlab"
        home.mkdir(mode=0o700)
        args = Namespace(symbols=SYMBOLS, group=None, through=END, max_calls=6)
        with patch.object(Path, "home", return_value=self.home), patch.object(h, "_backup_status"), \
                patch.object(q, "_check_archive"), \
                patch.object(q, "_backup", return_value={}) as save, patch.object(q, "_audit") as audit:
            first = q.run(args, home)
            self.assertEqual(first["remaining_endpoints"], 6)
            self.assertEqual(first["budget"]["available"], 0)
            self.remote.assert_called_once()
            self.remote.side_effect = ValueError("Stop")
            with self.assertRaisesRegex(ValueError, "Stop"):
                q.run(args, home)
            self.assertEqual(save.call_count, 2)
            audit.assert_not_called()
            self.remote.side_effect = self.reply
            self.assertEqual(q.run(args, home)["imported"], 2)
            audit.assert_called_once()
            self.assertEqual(save.call_count, 3)

    def test_failed_or_stale_backup_preflight_cannot_spend(self):
        home = self.home / ".quantlab"
        home.mkdir(mode=0o700)
        base = self.home / "Library/Application Support/QuantLab/Backup"
        (base / "bin").mkdir(parents=True)
        (base / "bin/backup.py").touch()
        args = Namespace(symbols=SYMBOLS, group=None, through=END, max_calls=3)
        status = dict(research=dict(snapshot="id"))
        with patch.object(Path, "home", return_value=self.home), patch.object(h, "_backup_status", return_value=status), \
                patch.object(subprocess, "run") as check:
            for code in (1, 0):
                check.return_value = subprocess.CompletedProcess([], code, json_bytes(dict(preflight="PASS", backups={})))
                with self.assertRaisesRegex(ValueError, "quota and research"):
                    q.run(args, home)
                self.assertEqual(check.call_args.args[0][-1], "--preflight")
        self.remote.assert_not_called()

    def test_invalid_limits_and_universe_never_spend(self):
        for limit in (False, 0, -1, 201):
            with self.assertRaises(ValueError):
                q.acquire(self.home, SYMBOLS, END, limit)
        for selected in (["XAR", "XAR"], ["SPY"], ["XYZ"], []):
            with self.assertRaises(ValueError):
                q.acquire(self.home, selected, END, 3)
        self.remote.assert_not_called()


class PaidBudgetTests(unittest.TestCase):
    def test_budget_requires_current_bounded_paid_policy(self):
        policy = dict(tier="historian", starts="2026-12-13", expires="2027-01-10", local_limit=150)
        now = datetime(2026, 12, 13, 20, tzinfo=UTC)
        reply = dict(status="budget", remaining=90, available=90, protected=0, utc_day=str(now.date()),
                     next_allowed_at=now.isoformat(), subscription=policy)
        with patch.object(h, "now", return_value=now), patch.object(subprocess, "run") as ssh:
            ssh.return_value.stdout = json_bytes(reply)
            self.assertEqual(h._remote("budget")[0]["subscription"], policy)
            upgraded = dict(policy, policy_version=2, local_limit=500)
            ssh.return_value.stdout = json_bytes(dict(reply, remaining=450, available=450, subscription=upgraded))
            self.assertEqual(h._remote("budget")[0]["subscription"], upgraded)
            for edits in (dict(local_limit=89), dict(local_limit=201), dict(tier="other"),
                          dict(policy_version=True), dict(policy_version=2, local_limit=501),
                          dict(starts="2026-12-14"), dict(expires="2026-12-13"), dict(local_limit=True)):
                ssh.return_value.stdout = json_bytes(dict(reply, subscription=dict(policy, **edits)))
                with self.assertRaisesRegex(ValueError, "budget"):
                    h._remote("budget")
