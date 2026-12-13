"""Actual offline pilot, mutable staging and owner decisions on an invented two-day calendar."""

import json
import unittest
from datetime import UTC, datetime
from unittest.mock import patch
from zipfile import ZipFile

import test_pilot_refresh as pilot
from quantlab import study_registration
from quantlab.codec import json_bytes
from quantlab.history import capture
from quantlab.history_inventory import stage
from quantlab.history_release import publish_release
from quantlab.pilot_reconciliation import _events
from quantlab.study_evidence import _decision, brief, build, main, publish
from test_history_inventory import CASH, HEADER
from test_history_qualification import DAYS, END, paired


class ThreeWayTests(unittest.TestCase):
    def setUp(self):
        self.bars = [dict(date=day, close=p, adjusted_close="100") for day, p in zip(DAYS, ("100", "49"))]
        self.panel = dict(bars=self.bars, splits=[dict(date=DAYS[1], ratio="2")])
        self.cash = {DAYS[1]: dict(cash="1.000", paid="2007-06-01")}

    def test_missing_not_zero_and_no_bridging(self):
        result = _events(DAYS, self.cash, self.cash, {}, self.panel, self.bars[1:])
        row = result["exceptions"][DAYS[1]]
        self.assertEqual(result["cash"], {"missing": 1})
        self.assertIsNone(row["conditional_cash_range_bp"])
        path = row["omission_scenario"]
        self.assertIsNone(path["paired"])
        self.assertEqual(float(path["eodhd"]["issuer_cash_effect_bp"]), 200)
        self.assertEqual(float(path["eodhd"]["adjusted_minus_with_cash_bp"]), 0)
        self.assertEqual(float(path["eodhd"]["adjusted_minus_without_cash_bp"]), 200)

    def test_original_terms_and_payment_are_distinct(self):
        second = {DAYS[1]: dict(cash="1.01", paid="2007-06-01")}
        third = {DAYS[1]: dict(cash="1", paid="2007-05-30")}
        result = _events(DAYS, self.cash, second, third, self.panel)
        self.assertEqual(result["cash"], {"issuer_marilux": 1})
        self.assertEqual(result["payment"], {"invalid": 1})
        self.assertEqual(float(result["largest_conditional_cash_range"]["bp"]), 2)
        self.assertEqual(_events(DAYS, self.cash, self.cash, self.cash, self.panel)["exceptions"], {})


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = pilot.RefreshTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.home = self.fixture.home
        self.enterContext(patch.object(study_registration, "LAST", DAYS[-1]))
        self.staged = self.home / "inventory"
        self.staged.mkdir()
        self.options = dict(batch="pilot", eodhd_snapshot=self.fixture.secondary, issuer=self.fixture.pilot.issuer,
                            marilux_snapshot=self.fixture.delivery(), capture_through=END)
        self.enterContext(patch("quantlab.market_study.run_study", side_effect=AssertionError("read only")))

    def report(self, **kwargs):
        return build(self.home, **{**self.options, "inventory": stage(self.home, self.staged, END)[0], **kwargs})

    def prices(self):
        name = "IEF_day_raw_2007-05-30_2007-05-31.zip"
        with ZipFile(self.staged / name, "w") as archive:
            archive.writestr(name.replace(".zip", ".csv"), "date,open,high,low,close,volume\n" +
                             "".join(f"{day},9,10,8,9,8\n" for day in DAYS))

    def test_staged_closes_never_fill_missing_paired_fund(self):
        self.prices()
        folder = paired(self.home / "partial", ("BIL", "SPY"))
        snapshot = capture(self.home, "Marilux", [folder], END)[0]
        report = self.report(marilux_snapshot=snapshot)
        self.assertEqual(report["decision"]["status"], "BLOCKED")
        fund = report["reconciliation"]["funds"]["IEF"]
        self.assertEqual(fund["staged_raw"]["paired"]["compared"], 0)
        self.assertEqual(fund["staged_raw"]["eodhd"]["differences"], 2)
        self.assertEqual(fund["paired"]["returns"], 0)
        self.assertIn("— | —", brief(report))

    def test_overlay_only_flags_disagreements_without_changing_formal_checks(self):
        (self.staged / "BIL_dividends.csv").write_text(HEADER + CASH)
        result = self.report()
        self.assertEqual(result["study"]["checks"]["qualification"], "Passed")
        self.assertEqual(result["decision"]["status"], "REVIEW")
        self.assertFalse(result["research_authorized"])
        self.assertIn("no row", brief(result))
        result["study"]["pins"]["evidence"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            _decision(result["study"], result["reconciliation"], {"sources": {}})

    def test_registration_requires_owner_and_replay_does_not_score(self):
        (self.staged / "QQQ_dividends.csv").write_text(HEADER + CASH)
        report = self.report()
        self.assertEqual(report["decision"]["status"], "AWAITING_APPROVAL")
        pins = report["study"]["pins"]
        approval = self.home / "approval.json"
        approval.write_bytes(json_bytes(dict(schema_version=1, decision="approve", approved_at_utc=datetime.now(UTC),
                                             snapshot_sha256=pins["snapshot"],
                                             qualification_sha256=pins["qualification"])))
        issuer = self.options["issuer"]
        release = publish_release(self.home, pins["snapshot"], evidence=issuer, approval=approval,
                                  symbols=study_registration.SYMBOLS)["release_sha256"]
        self.assertEqual(self.report(release=release)["decision"]["status"], "AWAITING_REGISTRATION")
        form = study_registration.template()
        form.update(decision="register", recorded_at_utc=datetime.now(UTC).isoformat(),
                    release_sha256=release, **dict.fromkeys(study_registration.OWNER_FIELDS, "Fixture"))
        owner = self.home / "owner.json"
        owner.write_bytes(json_bytes(form))
        key = study_registration.register(self.home, owner, issuer)["registration_sha256"]
        result = self.report(registration=key)
        self.assertEqual(result["decision"]["status"], "READY")
        self.assertFalse(result["research_authorized"])
        self.assertFalse((self.home / "history/market-studies").exists())
        with self.assertRaisesRegex(ValueError, "inputs"):
            self.report(registration=key, marilux_snapshot=self.fixture.pilot.primary)

    def test_report_replay_catches_changes_to_either_file(self):
        self.prices()
        result = self.report()
        target = self.home / "review"
        publish(result, target)
        publish(json.loads(json_bytes(result)), target, verify=True)
        with self.assertRaises(FileExistsError):
            publish(result, target)
        for name in ("decision.md", "evidence.json"):
            path = target / name
            raw = path.read_bytes()
            path.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "differs"):
                publish(result, target, verify=True)
            path.write_bytes(raw)

    def test_tampering_with_staged_bytes_fails_before_reporting(self):
        self.prices()
        inventory, manifest = stage(self.home, self.staged, END)
        key, = manifest["files"].values()
        (self.home / "history/objects" / key).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            build(self.home, inventory=inventory, **self.options)

    def test_cli_refuses_writing_in_archive(self):
        argv = ["review", "--home", str(self.home), "--batch", "pilot", "--eodhd-snapshot", "unused",
                "--issuer", "unused", "--inventory", "unused", "--marilux-snapshot", "unused",
                "--capture-through", DAYS[1], "--out", str(self.home / "bad")]
        with patch("sys.argv", argv), patch("sys.stderr"), self.assertRaises(SystemExit) as exc:
            main()
        self.assertEqual(exc.exception.code, 1)
        self.assertFalse((self.home / "bad").exists())
