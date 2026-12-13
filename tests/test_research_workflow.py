"""Offline deliveries through immutable datasets, owner decisions, accounting and replay."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import test_pilot_refresh as fixtures
from quantlab import action_corrections, research_dataset, research_workflow as wf
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.records import now


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.RefreshTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.home = fixture.home
        self.primary = fixture.delivery()
        self.reference = fixture.secondary
        self.events = fixture.pilot.issuer
        self.inputs = dict(snapshot=self.primary, references=[self.reference], symbols=["SPY", "BIL", "IEF"],
                           start="2007-05-30", through="2007-05-31", profile="buy_and_hold")
        self.config = dict(schema=1, starting_cash_usd="10000", fee_bp="5", slippage_bp="1",
                           benchmark="base", rolling_sessions=1, stress=[],
                           portfolios=dict(base=dict(weights=dict(SPY="1"), frequency="buy_and_hold"),
                                           mix=dict(weights=dict(IEF="0.8", BIL="0.2"), frequency="buy_and_hold")))
        self.enterContext(patch.object(wf, "_provenance", return_value={"commit": "test"}))

    def cli(self, *args, expect=0):
        with patch.dict(os.environ, QL_HOME=str(self.home)), patch("sys.argv", ["quantlab", "research", *map(str, args)]), \
                redirect_stdout(io.StringIO()) as stream:
            if expect:
                with self.assertRaises(SystemExit) as cm:
                    main()
                self.assertEqual(cm.exception.code, expect)
            else:
                main()
        return json.loads(stream.getvalue())

    def check(self, **extra):
        return research_dataset.assemble(self.home, self.events, **(self.inputs | extra))[0]

    def approval(self):
        report = self.check()
        self.assertEqual(report["blockers"], [])
        return dict(wf.approval_template(report), decision="approve", recorded_at_utc=now().isoformat(),
                    evidence_and_rights_review="Synthetic reviewed sources")

    def build(self):
        return wf.build(self.home, self.events, json_bytes(self.approval()), **self.inputs)["dataset_sha256"]

    def plan(self, dataset):
        return dict(wf.plan_template(dataset, self.config), decision="register", recorded_at_utc=now().isoformat(),
                    research_question="Fixture question", prior_and_previous_trials="No previous runs")

    def test_cli_through_both_ledgers_and_self_contained_replay(self):
        args = ["--snapshot", self.primary, "--reference", self.reference, "--symbols", "SPY", "BIL", "IEF",
                "--events", self.events, "--profile", "periodic", "--start", "2007-05-30", "--through", "2007-05-31"]
        report = self.cli("check", *args)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["report"]["research_authorized"])
        approved = self.home / "approve.json"
        approved.write_bytes(json_bytes(dict(report["approval_template"], decision="approve",
                                             recorded_at_utc=now().isoformat(), evidence_and_rights_review="Fixture")))
        build = self.cli("build", *args, "--approval", approved)
        self.assertEqual(build, self.cli("build", *args, "--approval", approved))
        dataset = build["dataset_sha256"]
        self.events.rename(self.home / "retired")
        self.assertEqual(report["report"], self.cli("verify", dataset)["report"])
        path = self.home / "plan.json"
        self.config["portfolios"]["mix"]["frequency"] = "monthly"
        path.write_bytes(json_bytes(self.config))
        draft = self.cli("template", dataset, "--config", path)
        self.assertEqual(draft["decision"], "draft")
        path.write_bytes(json_bytes(self.plan(dataset)))
        reg = self.cli("register", "--plan", path)["registration_sha256"]
        result = self.cli("run", reg)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result, self.cli("run", reg))
        key = result["study_sha256"]
        self.assertEqual(result, self.cli("replay", key))
        for name, sha in result["ledgers"].items():
            rows = self.cli("replay", key, "--ledger", name)
            self.assertEqual(digest(json_bytes(rows)), sha)
        (self.home / "history/objects" / sha).write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            wf.execute(self.home, key, replay=True)

    def test_failed_checks_never_publish_and_policy_cannot_be_switched(self):
        self.assertEqual(self.check(snapshot=self.paired_without_receipt())["status"], "BLOCKED")
        with self.assertRaisesRegex(ValueError, "exact report"):
            wf.build(self.home, self.events, json_bytes(self.approval()), **(self.inputs | dict(profile="periodic")))
        with self.assertRaisesRegex(ValueError, "follow the inputs"):
            wf.build(self.home, self.events, json_bytes(dict(self.approval(), recorded_at_utc="2000-01-01T00:00Z")),
                     **self.inputs)
        self.assertFalse((self.home / "history/research").exists())
        dataset = self.build()
        self.config["portfolios"]["mix"]["frequency"] = "annual"
        with self.assertRaisesRegex(ValueError, "periodic"):
            wf.register(self.home, json_bytes(self.plan(dataset)))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            wf.register(self.home, b'{"dataset_sha256":0,"dataset_sha256":1}')

    def paired_without_receipt(self):
        from quantlab.history import capture
        from test_history_qualification import paired, END
        return capture(self.home, "Marilux", [paired(self.home / "untimed", self.inputs["symbols"])], END)[0]

    def test_full_reference_split_ledger_is_explicit_and_cannot_mask_conflict(self):
        path = self.events / "evidence.json"
        record = json.loads(path.read_bytes())
        bil = record["funds"]["BIL"]
        splits = bil.pop("splits")
        path.write_bytes(json_bytes(record))
        self.assertEqual(self.check()["status"], "BLOCKED")
        result = self.check(reference_splits=True)
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(result["funds"]["BIL"]["reference_splits_used"])
        bil["splits"] = dict(splits, rows=[dict(date="2007-05-31", ratio="2")])
        path.write_bytes(json_bytes(record))
        self.assertEqual(self.check(reference_splits=True)["status"], "BLOCKED")

    def test_reopened_decision_stops_new_uses_but_original_study_replays(self):
        key = self.build()
        reg = wf.register(self.home, json_bytes(self.plan(key)))["registration_sha256"]
        study = wf.execute(self.home, reg)
        path = self.home / "case.json"
        raw = b"synthetic outstanding payment"
        (self.home / "case.txt").write_bytes(raw)
        doc = dict(file="case.txt", url="https://example.org/case", type="review", sha256=digest(raw), locator="1")
        row = dict(date="2007-05-31", kind="cash", status="OPEN", before=None, after=None,
                   reason="Needs review", sources=[doc])
        path.write_bytes(json_bytes(dict(schema=1, snapshot_sha256=self.reference, symbol="SPY",
                                         previous_sha256=None, decided_at_utc=now().isoformat(), changes=[row])))
        action_corrections.review(self.home, path, record=True)
        self.assertEqual(self.check()["status"], "BLOCKED")
        with self.assertRaisesRegex(ValueError, "decisions changed"):
            wf.execute(self.home, reg)
        self.assertEqual(study, wf.execute(self.home, study["study_sha256"], replay=True))

    def test_published_dataset_tampering_stops_registration(self):
        key = self.build()
        report, _ = wf.verify(self.home, key)
        (self.home / "history/objects" / report["artifacts"]["panel"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            wf.register(self.home, json_bytes(self.plan(key)))

    def test_reference_flags_block_only_the_affected_fund(self):
        from quantlab.history import capture
        from test_history_qualification import END
        folder = self.home / "providers/eodhd/historical/pilot/delivery"
        path = folder / "receipt.json"
        original = json.loads(path.read_bytes())
        path.write_bytes(json_bytes(dict(original, status="review", flags=["SPY-eod.json"])))
        ref = capture(self.home, "EODHD", [folder], END)[0]
        self.assertEqual(self.check(references=[ref])["status"], "BLOCKED")
        report = self.check(references=[ref], symbols=["BIL"])
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(any("flagged" in w for w in report["warnings"]))
        path.write_bytes(json_bytes(dict(original, status="review", flags=[])))
        ref = capture(self.home, "EODHD", [folder], END)[0]
        self.assertEqual(self.check(references=[ref], symbols=["BIL"])["status"], "BLOCKED")

    def test_rank_and_trade_flips_trigger_review_even_inside_limit(self):
        def side(excess, trade):
            metrics = dict(total_return="0.05", cagr="0.03", max_drawdown="0.01",
                           annualized_volatility=None, excess_return=excess)
            row = dict(date="2007-05-31", action="rebalance", wealth_usd="105", net_return="0",
                       drawdown="0", sleeves=dict(BIL=dict(trade_usd=trade)))
            return dict(summary={"mix": metrics}, ledgers={"mix": [row]})

        left = side("0.000001", "1")
        for right in (side("-0.000001", "1"), side("0.000001", "0")):
            self.assertTrue(wf._impact(left, right, "1", "100")["mix"]["review"])
        self.assertFalse(wf._impact(left, left, "1", "100")["mix"]["review"])
        right = side("0.000001", "1")
        right["ledgers"]["mix"][0]["wealth_usd"] = "104.98"
        impact = wf._impact(left, right, "1", "100")["mix"]
        self.assertTrue(impact["review"])
        self.assertEqual(impact["worst_sessions"]["wealth_usd"]["gap_bp"], 2)

    def test_missing_cash_inside_covered_endpoint_blocks_even_without_split_endpoint(self):
        from quantlab.history import capture
        from test_history_qualification import END
        folder = self.home / "providers/eodhd/historical/pilot/delivery"
        path = folder / "receipt.json"
        delivery = json.loads(path.read_bytes())
        del delivery["files"]["BIL-splits.json"]
        path.write_bytes(json_bytes(delivery))
        ref = capture(self.home, "EODHD", [folder], END)[0]
        path = self.events / "evidence.json"
        record = json.loads(path.read_bytes())
        record["funds"]["BIL"]["dividends"]["rows"] = [dict(date="2007-05-31", amount="0.0001")]
        path.write_bytes(json_bytes(record))
        report = self.check(references=[ref])
        self.assertEqual(report["status"], "BLOCKED")
        self.assertIn("2007-05-31 dividend_mismatch", report["funds"]["BIL"]["blockers"])
        self.assertIsNone(report["funds"]["BIL"]["reference_action_windows"]["splits"])
