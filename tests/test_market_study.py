"""End-to-end study rehearsal using invented issuer and price archives."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab import market_study, study_registration
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_qualification import qualify
from quantlab.history_release import publish_release
from quantlab.portfolio import simulate_portfolio
from test_history_qualification import DAYS, END, independent, paired


class MarketStudyTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.base / "archive"
        self.root = self.home / "history"
        self.events = independent(self.base / "events")
        self.owner = self.base / "owner.json"
        self.enterContext(patch.dict("os.environ", QL_HOME=str(self.home)))
        self.enterContext(patch.object(study_registration, "LAST", DAYS[-1]))
        self.symbols = ("SPY", "BIL", "IEF")
        directory = paired(self.base / "exports", self.symbols)
        config = directory / "bundle.toml"
        config.write_text(config.read_text().replace(".csv", ".zip"))
        for mode in ("raw", "adj"):
            path = directory / f"{mode}.csv"
            header, *rows = path.read_text().splitlines()
            with ZipFile(path.with_suffix(".zip"), "w") as archive:
                for symbol in self.symbols:
                    selected = [r for r in rows if symbol in r]
                    if symbol == "SPY":
                        selected[-1] = selected[-1].replace(",100", ",95")
                    if mode == "adj":
                        selected.reverse()
                    member = ("\n".join([header, *selected]) + "\n").encode()
                    archive.writestr(f"{symbol}_daily.csv", member)
                    if symbol == "SPY" and mode == "adj":
                        self.adjusted = digest(member)
            path.unlink()
        self.snapshot, _ = capture(self.home, "Marilux", [directory], END)
        self.release = self._approve(self.symbols)
        self.form = json.loads(self._cli("template"))
        self.form.update(decision="register", recorded_at_utc=datetime.now(UTC).isoformat(),
                         release_sha256=self.release["release_sha256"], owner_prior="Fixture only",
                         prior_knowledge_and_trials="Known paths", decision_this_could_change="Test",
                         personal_data_access_basis="Invented inputs")
        self.owner.write_bytes(json_bytes(self.form))

    def _approve(self, symbols):
        report = qualify(self.home, self.snapshot, evidence=self.events, symbols=symbols)
        approval = self.base / "approval.json"
        approval.write_bytes(json_bytes(dict(
            schema_version=1, decision="approve", approved_at_utc=datetime.now(UTC),
            snapshot_sha256=self.snapshot, qualification_sha256=digest(json_bytes(report)),
        )))
        return publish_release(self.home, self.snapshot, evidence=self.events, approval=approval, symbols=symbols)

    def _cli(self, operation, *args):
        words = ["quantlab", "market-study", operation, *args]
        if operation != "template":
            words.extend(["--events", str(self.events)])
        with patch("sys.argv", words), redirect_stdout(StringIO()) as out:
            main()
        return out.getvalue()

    def _register(self):
        return json.loads(self._cli("register", str(self.owner)))["registration_sha256"]

    def test_same_owner_filing_is_idempotent_across_concurrent_retries(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(study_registration.register, self.home, self.owner, self.events) for _ in range(2)]
            first, second = [task.result() for task in tasks]
        self.assertEqual(first, second)
        self.assertEqual(first["recorded_at_utc"], self.form["recorded_at_utc"])
        self.assertEqual(len(list((self.root / "registrations").iterdir())), 1)
        self.owner.write_bytes(json_bytes(dict(self.form, recorded_at_utc=datetime.now(UTC))))
        self.assertNotEqual(self._register(), first["registration_sha256"])

    def test_retry_does_not_repair_missing_ledger_or_recalculate_from_other_revision(self):
        registration = self._register()
        study = market_study.run_study(self.home, registration, self.events)
        receipt = json.loads((self.root / "market-studies" / study).read_bytes())
        with patch.object(market_study, "_provenance", return_value={}), \
                patch.object(market_study, "_scenarios") as calculate:
            with self.assertRaisesRegex(ValueError, "original study revision"):
                market_study.replay(self.home, study, self.events)
            calculate.assert_not_called()
        path = self.root / "objects" / receipt["results"]["5"]["portfolios"]["passive"]["ledger_sha256"]
        path.unlink()
        with self.assertRaisesRegex(ValueError, "Missing history object"):
            market_study.run_study(self.home, registration, self.events)
        self.assertFalse(path.exists())

    def test_readiness_replays_only_selected_input_and_never_runs_study(self):
        from quantlab.readiness import assess, render
        with patch.object(market_study, "_scenarios", side_effect=AssertionError):
            def check(**pin):
                return assess(self.home, events=self.events, **pin)
            snapshot = check(snapshot=self.snapshot)["treasury"]
            self.assertEqual(snapshot["status"], "Blocked")
            self.assertEqual(snapshot["checks"]["qualification"], "Passed")
            approved = check(release=self.release["release_sha256"])["treasury"]
            self.assertEqual(approved["status"], "Blocked")
            self.assertEqual(approved["checks"]["approval"], "Verified")
            small = self._approve(("SPY", "BIL"))
            self.assertIn("dates and funds", check(release=small["release_sha256"])["treasury"]["issues"][0])
            key = self._register()
            ready = check(registration=key)
            self.assertEqual(ready["treasury"]["status"], "Ready")
            self.assertNotIn("Fixture only", render(ready))
            self.assertFalse((self.root / "market-studies").exists())
            event = self.events / "evidence.json"
            event.write_bytes(event.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "approved qualification"):
                check(registration=key)

    def test_registered_run_replay_and_source_rows(self):
        key = self._register()
        self.owner.unlink()
        registration = json.loads(self._cli("verify-registration", key))
        self.assertNotIn("owner_prior", registration)
        result = json.loads(self._cli("run", key))
        self.assertEqual(set(result), {"study_sha256"})
        study = result["study_sha256"]
        self.assertEqual(market_study.run_study(self.home, key, self.events), study)
        receipt = json.loads(self._cli("replay", study))
        self.assertEqual(receipt["decision"]["status"], "keep_passive")
        self.assertEqual(receipt["registration_sha256"], key)
        self.assertEqual(receipt["release"], self.release)
        self.assertEqual(receipt["dataset"]["data_kind"], "market")
        self.assertEqual(set(receipt["results"]), {"5", "15"})
        for scenario in receipt["results"].values():
            events = scenario["crisis_replay"]
            self.assertEqual(set(events), set(study_registration.STRESS_WINDOWS))
            self.assertTrue(all(value is None for value in events.values()))
        html = self._cli("replay", study, "--dashboard")
        self.assertEqual(digest(html.encode()), receipt["dashboard_sha256"])
        self.assertNotIn("Fixture only", html)
        self.assertIn(key, html)
        self.assertIn(self.release["release_sha256"], html)
        for group in receipt["results"].values():
            self.assertEqual(group["robustness"]["down_intervals"], 1)
        self.assertIn("same_equity", receipt["results"]["5"]["diagnostics"])
        ledger = self._cli("replay", study, "--ledger", "candidate", "--fee", "15")
        summary = receipt["results"]["15"]["portfolios"]["candidate"]
        self.assertEqual(digest(ledger.encode()), summary["ledger_sha256"])
        rows = json.loads(ledger)
        spy = next(s for s in rows[0]["sleeves"] if s["symbol"] == "SPY")
        self.assertEqual(spy["raw_source"]["row_number"], 1)
        self.assertEqual(spy["adjusted_source"], dict(row_number=2, sha256=self.adjusted))
        self.assertAlmostEqual(Decimal(rows[-1]["wealth_after_fees_usd"]),
                               Decimal(9700) / Decimal("1.0015"), delta=Decimal("1e-21"))
        other = receipt["results"]["5"]["portfolios"]["equity"]["ledger_sha256"]
        (self.root / "objects" / other).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            market_study.replay(self.home, study, self.events)

    def test_rejects_unapproved_mandates_and_incomplete_owner_records(self):
        for changes in (
            dict(decision="draft"), dict(owner_prior=" "), dict(protocol_sha256="a" * 64),
            dict(recorded_at_utc="2007-05-30T00:00:00Z"), dict(recorded_at_utc="2999-01-01T00:00:00Z"),
            dict(recorded_at_utc="2020-12-31T22:00:00"), dict(release_sha256="../x"),
            dict(protocol=dict(self.form["protocol"], min_drawdown_relief="0.02")),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.owner.write_bytes(json_bytes(dict(self.form, **changes)))
                study_registration.register(self.home, self.owner, self.events)
        self.owner.write_bytes(b'{"decision":"draft",' + json_bytes(self.form)[1:])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            study_registration.register(self.home, self.owner, self.events)
        self.assertFalse((self.root / "registrations").exists())

    def test_release_must_cover_all_study_assets_and_exact_window(self):
        small = self._approve(("BIL", "SPY"))
        self.owner.write_bytes(json_bytes(dict(self.form, release_sha256=small["release_sha256"],
                                               recorded_at_utc=datetime.now(UTC))))
        with self.assertRaisesRegex(ValueError, "study funds"):
            study_registration.register(self.home, self.owner, self.events)
        with patch.object(study_registration, "LAST", "2026-12-11"):
            full = dict(study_registration.template(), **{k: v for k, v in self.form.items()
                                                          if k not in ("protocol", "protocol_sha256")})
            self.owner.write_bytes(json_bytes(full))
            with self.assertRaisesRegex(ValueError, "exact study dates"):
                study_registration.register(self.home, self.owner, self.events)

    def test_rehashed_registration_or_changed_evidence_blocks_before_accounting(self):
        key = self._register()
        file = self.root / "registrations" / key
        altered = json_bytes(dict(json.loads(file.read_bytes()), max_growth_cost="0.9"))
        file.with_name(digest(altered)).write_bytes(altered)
        with patch.object(market_study, "_scenarios") as calculation:
            with self.assertRaisesRegex(ValueError, "registration replay"):
                market_study.run_study(self.home, digest(altered), self.events)
            event = self.events / "evidence.json"
            event.write_bytes(event.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "approved qualification"):
                market_study.run_study(self.home, key, self.events)
            calculation.assert_not_called()
        self.assertFalse((self.root / "market-studies").exists())

    def test_preflight_is_read_only_and_execution_requires_clean_revision(self):
        from quantlab.study_workflow import workflow
        with patch.object(market_study, "_scenarios", side_effect=AssertionError), \
                patch("quantlab.readiness._trend", side_effect=AssertionError):
            report = workflow(self.home, self.events, snapshot=self.snapshot)
            self.assertEqual(report["checks"]["approval"], "Waiting")
            self.assertEqual(report["status"], "BLOCKED")
            key = self._register()
            self.assertEqual(json.loads(self._cli("check", "--registration", key))["status"], "READY")
            with patch("quantlab.study_workflow._provenance", return_value={"dirty": True}), \
                    redirect_stderr(StringIO()), self.assertRaises(SystemExit) as stop:
                self._cli("execute", key)
            self.assertEqual(stop.exception.code, 1)
            self.assertFalse((self.root / "market-studies").exists())

    def test_workflow_verifies_eight_ledgers_and_rejects_an_incorrect_decision(self):
        from quantlab.study_workflow import cross_check
        key = self._register()
        revision = {"dirty": False, "commit": "fixture"}
        with patch("quantlab.study_workflow._provenance", return_value=revision), \
                patch.object(market_study, "_provenance", return_value=revision):
            with patch("quantlab.study_workflow.cross_check", side_effect=ValueError("incorrect decision")), \
                    redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                self._cli("execute", key)
            self.assertFalse((self.root / "market-studies").exists())
            output = self._cli("execute", key)
            self.assertNotIn("Fixture only", output)
            report = json.loads(output)
            study = report["pins"]["study"]
            self.assertEqual(self._cli("confirm", study), output)
            self.assertEqual(report["status"], "VERIFIED")
            self.assertEqual(report["verification"], dict(ledgers=8, sessions_per_ledger=2, decision="keep_passive"))
            receipt, files = market_study.replay(self.home, study, self.events)
            from quantlab.study_workflow import workflow
            with patch.object(market_study, "_scenarios", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "audit snapshot"):
                    workflow(self.home, self.events, study=study, expected_snapshot="e" * 64)
            receipt["decision"]["status"] = "worth_observation"
            with self.assertRaisesRegex(ValueError, "thresholds"):
                cross_check(receipt, files)
            path = "15/defensive"
            rows = json.loads(files[path])
            receipt["decision"]["status"] = "keep_passive"
            for field in ("net_interval_return", "fees_usd", "drawdown", "turnover", "traded_usd"):
                files[path] = json_bytes([rows[0], dict(rows[-1], **{field: "0.5"})])
                receipt["results"]["15"]["portfolios"]["defensive"]["ledger_sha256"] = digest(files[path])
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Independent"):
                    cross_check(receipt, files)

    def test_public_simulator_and_independent_ledger_checks(self):
        inputs = study_registration.verified_inputs(self.home, self._register(), self.events)
        dataset = market_study._market_dataset(self.home, *inputs)
        with self.assertRaisesRegex(ValueError, "synthetic"):
            simulate_portfolio(dataset, {"SPY": Decimal(1)})
        original = market_study._account

        def corrupted(*args):
            result = original(*args)
            first, last = result.ledger
            return replace(result, ledger=(replace(first, fees_usd=Decimal(0)), last))

        with patch.object(market_study, "_account", side_effect=corrupted):
            with self.assertRaisesRegex(ValueError, "Independent"):
                market_study._scenarios(dataset, inputs[0])
