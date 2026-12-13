"""Offline historical acquisition, checkpoint replay and original import contract."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from quantlab import eodhd_history as h
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture, verify
from quantlab.history_coverage import STARTS
from quantlab.history_events import _read_evidence

START, END = date(2024, 1, 2), date(2024, 1, 3)


class HistoricalAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.batch = self.home / "providers/eodhd/historical/pilot"
        self.clock = datetime(2024, 1, 4, 12, tzinfo=UTC)
        self.enterContext(patch.object(h, "now", side_effect=lambda: self.clock + timedelta(seconds=1)))
        self.ssh = self.enterContext(patch.object(subprocess, "run", side_effect=self.reply))
        self.spec = h.plan(START, END, ["SPY"])
        self.bodies = {}
        self.interrupt = None

    def reply(self, command, *, input, **kwargs):
        self.assertEqual(command, h._SSH)
        request = input.decode().strip()
        if request == "budget" or self.interrupt == "budget":
            info = dict(status="budget", available=0, remaining=16, protected=16,
                        next_allowed_at=self.clock.isoformat(), utc_day=str(self.clock.date()))
            return subprocess.CompletedProcess(command, 0, json_bytes(info))
        if self.interrupt == "network":
            raise subprocess.CalledProcessError(1, command, stderr=b"private token")
        _, _, symbol, kind, first, last = request.split()
        self.clock += timedelta(seconds=7)
        p = 100 + list(STARTS).index(symbol)
        rows = [dict(date=day, symbol=symbol, open=p, high=p, low=p, close=p,
                     adjusted_close=p, volume=100) for day in (last, first)] if kind == "eod" else []
        raw = self.bodies.get(kind, b" " + json_bytes(rows))
        info = dict(status="ok", sha256=digest(raw), request=request, received=self.clock.isoformat(),
                    reserved=(self.clock - timedelta(seconds=1)).isoformat())
        return subprocess.CompletedProcess(command, 0, json_bytes(info) + raw)

    def download(self, calls=3):
        return h.process(self.home, "pilot", self.spec, calls)

    def test_repeat_probe_never_advances_to_actions(self):
        args = ["quantlab", "eodhd-history", "probe", "pilot", "--start", str(START), "--through", str(END)]
        for expected_calls in (1, 0):
            with patch.dict(os.environ, QL_HOME=str(self.home)), patch("sys.argv", args), redirect_stdout(StringIO()) as out:
                main()
            result = json.loads(out.getvalue())
            self.assertEqual((result["status"], result["calls_this_run"]), ("PRICE_VERIFIED", expected_calls))
            self.assertEqual((result["remaining_endpoints"], result["next_file"]), (8, "BIL-div.json"))
            price = result["verified_prices"]["BIL-eod.json"]
            self.assertEqual((price["first"], price["through"], price["rows"]), (str(START), str(END), 2))
        self.ssh.assert_called_once()
        self.assertFalse((self.batch / "delivery").exists())
        pilot = h.plan(START, END, h._PILOT)
        self.assertEqual(h.process(self.home, "pilot", pilot, 8)["calls_this_run"], 8)
        self.assertEqual(self.ssh.call_count, 9)

    def test_probe_rejects_short_history_and_cannot_skip_to_next_endpoint(self):
        self.bodies["eod"] = json_bytes([dict(date=str(END), open=1, high=1, low=1, close=1,
                                              adjusted_close=1, volume=50)])
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "Rejected SPY-eod"):
                h.process(self.home, "pilot", self.spec, 1, probe=True)
        self.ssh.assert_called_once()
        self.assertFalse((self.batch / "delivery").exists())

    def _backup_fixture(self):
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        archive = self.home / ".quantlab"
        archive.mkdir(mode=0o700)
        base = self.home / "Library/Application Support/QuantLab/Backup"
        base.mkdir(parents=True)
        stamp = self.clock.isoformat()
        job = dict(ok=True, checked=stamp, restored=stamp, checked_all=stamp, snapshot="a" * 64,
                   verified_ids=["a" * 64])
        for name in ("collector", "research"):
            (base / f"{name}.json").write_bytes(json_bytes(job))
        (base / "status.json").write_bytes(json_bytes(dict(collector=job, research=job)))
        return archive, base

    def test_preflight_checks_fresh_batch_without_writing_or_spending(self):
        archive, _ = self._backup_fixture()
        info = dict(status="budget", utc_day=str(self.clock.date()), protected=0, remaining=15,
                    available=15, next_allowed_at=self.clock.isoformat())
        self.ssh.side_effect = None
        for delay, expected in ((0, "READY_FOR_PROBE"), (600, "WAIT")):
            reply = dict(info, next_allowed_at=(self.clock + timedelta(seconds=delay)).isoformat())
            self.ssh.return_value = subprocess.CompletedProcess(h._SSH, 0, json_bytes(reply))
            report = h.preflight(archive, "pilot", self.spec)
            self.assertEqual(report["status"], expected)
            self.assertFalse(report["entitlement_checked"])
            self.assertTrue(report["enough_slots_for_plan"])
        self.assertFalse(list(archive.iterdir()))
        for changes in (dict(available=16), dict(utc_day="2024-01-03"), dict(remaining=True)):
            self.ssh.return_value = subprocess.CompletedProcess(h._SSH, 0, json_bytes(dict(info, **changes)))
            with self.assertRaisesRegex(ValueError, "budget"):
                h.preflight(archive, "pilot", self.spec)
        self.assertTrue(all(call.kwargs["input"] == b"budget\n" for call in self.ssh.call_args_list))

    def test_preflight_blocks_missing_backup_coverage_and_existing_batches(self):
        archive, base = self._backup_fixture()
        self.assertEqual(h.preflight(archive, "pilot", self.spec)["status"], "WAIT")
        self.ssh.reset_mock()
        with self.assertRaisesRegex(ValueError, "backed-up"):
            h.preflight(self.home, "pilot", self.spec)
        (archive / "providers/eodhd/historical/used").mkdir(mode=0o700, parents=True)
        for path in archive.rglob("*"):
            path.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "unused"):
            h.preflight(archive, "used", self.spec)
        self.clock += timedelta(hours=4)
        with self.assertRaisesRegex(ValueError, "timestamp"):
            h.preflight(archive, "pilot", self.spec)
        self.clock -= timedelta(hours=4)
        (base / "research.pending").touch()
        with self.assertRaisesRegex(ValueError, "research backup"):
            h.preflight(archive, "pilot", self.spec)
        self.ssh.assert_not_called()

    def test_inception_budget_is_bounded_and_expires(self):
        self.ssh.side_effect = None
        for day, count in ((13, 27), (13, 28), (14, 19)):
            self.clock = datetime(2026, 12, day, 12, tzinfo=UTC)
            info = dict(status="budget", utc_day=str(self.clock.date()), protected=0,
                        remaining=count, available=count, next_allowed_at=self.clock.isoformat())
            self.ssh.return_value = subprocess.CompletedProcess(h._SSH, 0, json_bytes(info))
            if count == 27:
                self.assertEqual(h._remote("budget")[0]["available"], 27)
            else:
                with self.assertRaisesRegex(ValueError, "budget"):
                    h._remote("budget")

    def test_incomplete_or_unverified_backup_cannot_spend_on_resume(self):
        archive, base = self._backup_fixture()
        h.process(archive, "pilot", self.spec, 1, probe=True)
        checkpoint = base / "research.json"
        saved = checkpoint.read_bytes()
        checkpoint.write_bytes(json_bytes(dict(json.loads(saved), verified_ids=[])))
        with self.assertRaisesRegex(ValueError, "research backup"):
            h.process(archive, "pilot", self.spec, 2)
        with self.assertRaisesRegex(ValueError, "research backup"):
            h.process(archive, "fresh", self.spec, 1, probe=True)
        self.assertFalse((archive / "providers/eodhd/historical/fresh").exists())
        checkpoint.write_bytes(saved)
        pending = base / "collector.pending"
        pending.symlink_to("missing")
        with self.assertRaisesRegex(ValueError, "collector backup"):
            h.process(archive, "pilot", self.spec, 2)
        pending.unlink()
        self.clock += timedelta(hours=4)
        with self.assertRaisesRegex(ValueError, "timestamp"):
            h.process(archive, "pilot", self.spec, 2)
        self.assertEqual(h.process(archive, "pilot")["completed_calls"], 1)
        self.assertEqual(h.process(archive, "pilot", self.spec, 1, probe=True)["calls_this_run"], 0)
        self.ssh.assert_called_once()

    def test_download_checks_private_path_even_without_preflight(self):
        folder = self.home / "providers"
        folder.mkdir()
        folder.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private batch"):
            self.download()
        self.assertFalse(self.batch.exists())
        self.ssh.assert_not_called()

    def _audit_module(self):
        source = Path(__file__).resolve().parents[1] / "collector"
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(source / "backup"), str(source), *sys.path]))
        import audit_history
        return audit_history

    def test_offline_backup_audit_requires_both_vaults_and_distinct_reservations(self):
        audit = self._audit_module()
        from history_request import INCEPTION

        self.assertEqual(INCEPTION, {s: str(d) for s, d in STARTS.items() if s != "BIL"})
        lab = self.home / ".quantlab"
        lab.mkdir(mode=0o700)
        with patch.object(audit.b, "LAB", lab):
            result = h.process(lab, "pilot", self.spec, 3)
            delivery = Path(result["delivery"])
            key, _ = capture(lab, "EODHD", [delivery], END)
            self.ssh.reset_mock()
            entries = audit.b.manifest(self.home, [lab])
            research = dict(authority=audit.b.protected_files(entries))
            receipt = json.loads((delivery / "receipt.json").read_bytes())
            ledger = {}
            for i, row in enumerate(sorted(receipt["files"].values(), key=lambda r: r["reserved"])):
                raw = json.dumps(dict(reserved=row["reserved"]), indent=2).encode()
                ledger[f"calls/2024-01-04-{i:02}"] = digest(raw)
            collector = dict(history=ledger)
            report = audit.reconcile(lab, collector, research)
            self.assertEqual(report["reservations_matched"], 3)
            self.assertEqual(report["batches"]["pilot"]["snapshots"], [key])
            self.assertFalse(report["research_authorized"])
            ledger.popitem()
            with self.assertRaisesRegex(audit.b.Failure, "reservation"):
                audit.reconcile(lab, collector, research)
            research["authority"].pop(".quantlab/history/snapshots/" + key)
            with self.assertRaisesRegex(audit.b.Failure, "research backup"):
                audit.reconcile(lab, collector, research)
            self.ssh.assert_not_called()

    def test_reservation_cannot_be_reused_or_shifted_between_allowances(self):
        audit = self._audit_module()
        stamp = "2026-12-13T12:00:00+00:00"
        sha = digest(json.dumps(dict(reserved=stamp, purpose="historian_inception"), indent=2).encode())
        calls = {sha: ("2026-12-13", 33)}
        for symbol, first, index in (("BIL", "2007-05-30", 33), ("SPY", "1993-01-29", 32),
                                     ("SPY", "1993-01-29", 60)):
            with self.assertRaisesRegex(audit.b.Failure, "reservation"):
                audit.match_attempt({sha: ("2026-12-13", index)}, stamp, symbol, first, "2026-12-11")
        audit.match_attempt(calls, stamp, "SPY", "1993-01-29", "2026-12-11")
        with self.assertRaisesRegex(audit.b.Failure, "reservation"):
            audit.match_attempt(calls, stamp, "SPY", "1993-01-29", "2026-12-11")

    def test_expired_sudo_gives_safe_recovery_instructions(self):
        self.ssh.side_effect = subprocess.CalledProcessError(1, h._SSH,
            stderr=b"sudo: a password is required\nprivate message")
        with self.assertRaisesRegex(ValueError, "sudo -v") as exc:
            h._remote("budget")
        self.assertNotIn("private message", str(exc.exception))

    def test_plan_is_offline_with_no_archive_and_fixed_session_count(self):
        args = ["quantlab", "eodhd-history", "plan", "--through", "2023-12-29"]
        with patch.dict(os.environ, QL_HOME=""), patch("sys.argv", args), redirect_stdout(StringIO()) as out:
            main()
        plan = json.loads(out.getvalue())
        self.assertEqual((plan["planned_calls"], plan["symbols"]), (9, ["BIL", "IEF", "SPY"]))
        with patch.object(h, "now", return_value=datetime(2026, 12, 13, tzinfo=UTC)):
            full = h.plan(date(2007, 5, 30), date(2026, 12, 11), STARTS)
        self.assertEqual((full["expected_price_rows"], full["planned_calls"]), (49170, 30))
        for first, end in ((date(2024, 1, 1), END), (START, date(2024, 1, 4)), (END, START)):
            with self.assertRaises(ValueError):
                h.plan(first, end, ["SPY"])
        self.ssh.assert_not_called()

    def test_pause_replay_resume_import_and_no_refetch(self):
        paused = self.download(1)
        self.assertEqual(paused["status"], "INCOMPLETE")
        self.assertEqual((paused["remaining_endpoints"], paused["next_file"]), (2, "SPY-div.json"))
        self.assertFalse((self.batch / "delivery").exists())
        self.assertEqual(h.process(self.home, "pilot")["completed_calls"], 1)
        self.interrupt = "budget"
        self.assertEqual(self.download()["budget"]["protected"], 16)
        self.interrupt = None
        result = self.download()
        self.assertEqual((result["status"], result["calls_this_run"]), ("COLLECTED", 2))
        directory = Path(result["delivery"])
        self.assertTrue((directory / "SPY-eod.json").read_bytes().startswith(b" ["))
        self.assertEqual(self.download()["calls_this_run"], 0)
        self.assertEqual(h.process(self.home, "pilot")["receipt_sha256"], result["receipt_sha256"])
        self.assertEqual(self.ssh.call_count, 4)
        key, manifest = capture(self.home, "EODHD", [directory], END)
        self.assertEqual(verify(self.home, key)["normalized_sha256"], result["normalized_sha256"])
        self.assertEqual(manifest["funds_present"], 1)
        self.assertEqual(_read_evidence(directory, {"provider": "Marilux"})[0], "EODHD")

    def test_cli_budget_and_bounded_spending(self):
        args = ["quantlab", "eodhd-history"]
        with patch("sys.argv", [*args, "budget"]), redirect_stdout(StringIO()) as out:
            main()
        self.assertEqual(json.loads(out.getvalue())["available"], 0)
        command = [*args, "download", "pilot", "--start", str(START), "--through", str(END),
                   "--symbols", "SPY", "--max-calls", "1"]
        with patch.dict(os.environ, QL_HOME=str(self.home)), patch("sys.argv", command), redirect_stdout(StringIO()) as out:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(json.loads(out.getvalue())["completed_calls"], 1)
        self.assertEqual(self.ssh.call_count, 2)

    def test_unauthorized_response_stops_without_saving_body(self):
        self.ssh.side_effect = None
        self.ssh.return_value = subprocess.CompletedProcess(h._SSH, 0, b'{"status":"http","code":403}\nprivate message')
        with self.assertRaisesRegex(ValueError, "HTTP 403") as exc:
            self.download()
        self.assertNotIn("private message", str(exc.exception))
        self.assertEqual(list(self.batch.glob("*.part")), [])
        self.ssh.assert_called_once()

    def test_failed_send_is_safe_and_valid_checkpoints_are_reused(self):
        self.download(1)
        self.interrupt = "network"
        with self.assertRaisesRegex(ValueError, "Pi request failed") as exc:
            self.download()
        self.assertNotIn("private token", str(exc.exception))
        self.interrupt = None
        self.clock += timedelta(days=1)
        result = self.download()
        self.assertEqual((result["status"], result["calls_this_run"]), ("REVIEW", 2))
        self.assertEqual(len(result["retrieval_days"]), 2)
        self.assertEqual(json.loads((self.batch / "delivery/receipt.json").read_bytes())["status"], "review")
        self.assertEqual(h.process(self.home, "pilot")["status"], "REVIEW")

    def test_pi_replay_after_lost_ssh_reply_and_lost_mac_tail_costs_no_extra_calls(self):
        # Exercise the real wire format, Pi ledger, Mac resumptions and importer. No SSH or HTTP.
        with patch.dict(sys.modules), patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "collector"),
                                                               *sys.path]):
            import history_request as pi

        root = self.home / "synthetic-pi"
        root.mkdir()
        self.clock = datetime(2024, 1, 6, 12, tzinfo=UTC)
        self.enterContext(patch.object(pi.daily, "check_activation"))
        self.enterContext(patch.object(pi.c, "token", return_value=b"fake-token"))
        self.enterContext(patch.object(pi.c, "now", side_effect=lambda: self.clock))
        self.enterContext(patch.object(pi.c.time, "sleep", side_effect=AssertionError("unexpected wait")))
        prices = json_bytes([dict(date=str(day), open=100, high=100, low=100, close=100, volume=50,
                                  adjusted_close=100) for day in (START, END)])
        send = self.enterContext(patch.object(pi.c, "request", side_effect=[
            (200, None, prices), (200, None, b"[]"), (200, None, b"[]")]))

        def bridge(command, *, input, **kwargs):
            self.clock += timedelta(seconds=8)
            header, body = pi.handle(root, input.decode("ascii").strip())
            if self.ssh.call_count == 1:
                raise subprocess.TimeoutExpired(command, timeout=270)
            return subprocess.CompletedProcess(command, 0, pi._frame(header, body))

        self.ssh.side_effect = bridge
        with self.assertRaisesRegex(ValueError, "Pi request failed"):
            self.download()
        recovered = self.download(1)
        self.assertEqual((recovered["calls_this_run"], recovered["recovered_responses"]), (0, 1))
        self.download(1)
        tail = self.batch / "SPY-div.json.part"
        saved = tail.read_bytes()
        tail.unlink()
        result = self.download()
        self.assertEqual(tail.read_bytes(), saved)
        self.assertEqual((result["calls_this_run"], result["recovered_responses"]), (1, 1))
        self.assertEqual(len(pi.c.Quota(root, None).times), 3)
        self.assertEqual(send.call_count, 3)
        self.assertEqual(h.process(self.home, "pilot")["status"], "COLLECTED")
        _, manifest = capture(self.home, "EODHD", [Path(result["delivery"])], END)
        self.assertEqual(manifest["normalized_sha256"], result["normalized_sha256"])

    def test_missing_price_day_blocks_actions_and_preserves_evidence(self):
        self.bodies["eod"] = b"[]"
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "Rejected SPY-eod"):
                self.download()
        self.assertTrue((self.batch / "SPY-eod.json.part").is_file())
        self.assertFalse((self.batch / "delivery").exists())
        self.ssh.assert_called_once()

    def test_scope_change_deleted_checkpoint_and_tamper_stop_before_calls(self):
        self.download(2)
        with self.assertRaisesRegex(ValueError, "plan changed"):
            h.process(self.home, "pilot", h.plan(START, END, ["IEF"]), 1)
        part = self.batch / "SPY-eod.json.part"
        part.write_bytes(part.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.download()
        part.unlink()
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.download()
        self.assertEqual(self.ssh.call_count, 2)

    def test_delivery_corruption_and_unapproved_calls(self):
        for calls in (0, -1, 31, True, None):
            with self.assertRaises(ValueError):
                self.download(calls)
        with self.assertRaises(ValueError):
            h.process(self.home, "../escape", self.spec, 1)
        self.ssh.assert_not_called()
        self.download()
        (self.batch / "delivery" / "receipt.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.download()
        self.assertEqual(self.ssh.call_count, 3)

    def test_known_control_warnings_survive_import(self):
        self.spec = h.plan(date(2017, 11, 29), date(2017, 11, 30), ["BIL"])
        result = self.download()
        self.assertEqual(result["status"], "REVIEW")
        self.assertIn("BIL-splits.json", result["warnings"])
        _, manifest = capture(self.home, "EODHD", [Path(result["delivery"])], date(2017, 11, 30))
        self.assertEqual(manifest["funds"]["BIL"]["evidence"]["flagged_responses"], ["BIL-splits.json"])

    def test_adjustment_disagreement_is_visible_before_import(self):
        self.bodies["div"] = b'[{"date":"2024-01-03","currency":"USD","unadjustedValue":5}]'
        result = self.download()
        self.assertEqual(result["status"], "REVIEW")
        self.assertIn("return_gap on 2024-01-03", result["warnings"]["SPY-eod.json"])
        self.assertEqual(h.process(self.home, "pilot")["warnings"], result["warnings"])
        receipt = json.loads((self.batch / "delivery/receipt.json").read_bytes())
        self.assertEqual(receipt["flags"], ["SPY-eod.json"])

    def test_sparse_cash_and_gradual_adjustment_drift(self):
        spec = dict(self.spec, first="2023-01-03")
        panel = dict(dividends=[dict(date="2023-12-01")])
        self.assertIn("Longest gap", h._warnings("SPY", "div", panel, spec)[0])
        bars = [dict(date=day, open="100", high="100", low="100", close="100", volume="123", adjusted_close=adj)
                for day, adj in zip(["2024-01-02", "2024-01-03", "2024-01-04"], ["100", "100.006", "100.012"])]
        issues = h._consistency(dict(bars=bars, dividends=[], splits=[]))
        self.assertIn("cumulative_factor_drift", issues[0])

    def test_changed_checkpoint_time_breaks_chain_before_any_new_call(self):
        self.download(2)
        price = self.batch / "SPY-eod.json.part"
        price.write_bytes(price.read_bytes().replace(b"12:00:06", b"12:00:05"))
        with self.assertRaisesRegex(ValueError, "identity"):
            self.download()
        self.assertEqual(self.ssh.call_count, 2)

    def test_multi_fund_action_date_and_runtime_failures(self):
        self.spec = h.plan(START, END, ["IEF", "SPY"])
        self.assertEqual(self.download(4)["completed_calls"], 4)
        self.bodies["div"] = b'[{"date":"2024-01-01","currency":"USD","unadjustedValue":1}]'
        with self.assertRaisesRegex(ValueError, "Rejected SPY-div"):
            self.download()
        self.assertEqual(self.ssh.call_count, 5)
