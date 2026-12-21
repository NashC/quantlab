from unittest import TestCase
from unittest.mock import patch

import test_explore as fixtures
from quantlab import explore_batch as batch, explore_variants as variants


class BatchTests(TestCase):
    def setUp(self):
        fx = fixtures.ExplorationTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        self.root = fx.root / "library"
        self.source = dict(database=fx.database, quality=fx.quality)
        def variant(mode):
            return dict(name=mode, start="2025-03-31", through="2025-04-02",
                        benchmark=dict(weights={"QQQ":"100"}, frequency="buy_and_hold"),
                        portfolio=dict(weights={"BIL":"30", "QQQ":"70"}, frequency=mode),
                        starting_cash_usd="13000", fee_bp="7")
        self.plan = dict(schema=1, question="Rebalance?", variants=[variant("monthly"), variant("quarterly")])
        self.enterContext(patch.object(variants, "_provenance", return_value={"dirty":False}))

    def test_resume_and_reopen_after_source_removed(self):
        run = variants.run
        def interrupted(root, request, **kwargs):
            if request["name"] == "quarterly":
                raise RuntimeError
            return run(root, request, **kwargs)
        with patch.object(variants, "run", interrupted), self.assertRaises(RuntimeError):
            batch.run(self.root, self.plan, **self.source)
        self.assertEqual(batch.saved(self.root), [])
        with patch.object(variants, "run", wraps=run) as called:
            result = batch.run(self.root, self.plan, **self.source)
            self.assertEqual(called.call_count, 1)
        key, plan, reports = result
        self.assertEqual(batch.saved(self.root), [dict(id=key, question=plan["question"])])
        for request, report in zip(plan["variants"], reports):
            self.assertEqual(run(self.root, request, **self.source), report)
        for path in self.source.values():
            path.unlink()
        self.assertEqual(result, batch.reopen(self.root, key))
        (self.root / "runs" / (variants.identifier(reports[0]) + ".json")).write_text("{}")
        with self.assertRaises(ValueError):
            batch.reopen(self.root, key)

    def test_preflight_binds_exact_plan_and_pin(self):
        from quantlab import panel_check
        result = batch.run(self.root, self.plan, **self.source)
        pin = self.root / "pins" / result[2][0]["bundle_sha256"]
        with patch("quantlab.research_engine.simulate", side_effect=AssertionError):
            evidence = panel_check.check(self.plan, pin)
        self.assertNotIn("result", evidence)
        self.assertEqual(panel_check.verify_handoff(evidence, result)["batch"], result[0])
        with self.assertRaisesRegex(ValueError, "identity"):
            panel_check.verify_handoff(evidence, ("f"*64, *result[1:]))
        with self.assertRaisesRegex(ValueError, "scope"):
            panel_check.verify_handoff(dict(evidence, addresses=[]), result)
        evidence["quality_sha256"] = "f"*64
        with self.assertRaisesRegex(ValueError,"Changed inputs"):
            panel_check.verify_handoff(evidence,result)

    def test_independent_batch_audit(self):
        from quantlab import explore_audit, explore_inputs
        _, _, reports = batch.run(self.root, self.plan, **self.source)
        pin = self.root / "pins" / reports[0]["bundle_sha256"]
        data, _ = explore_inputs.read_bundle(pin, None)
        explore_audit.audit_batch(data, reports)
        reports[1]["result"]["ledgers"]["portfolio"][-1]["wealth_usd"] = "1"
        with self.assertRaises(ValueError):
            explore_audit.audit_batch(data, reports)

    def test_reuse_only_common_benchmark(self):
        from quantlab import research_engine
        with patch.object(research_engine, "_account_marks", wraps=research_engine._account_marks) as calc:
            first = batch.run(self.root, self.plan, **self.source)
            self.assertEqual(calc.call_count, 3)
            self.assertEqual(first, batch.reopen(self.root, first[0]))
            self.assertEqual(calc.call_count, 7)

    def test_new_fee_invalidates_resume(self):
        old = batch.run(self.root, self.plan, **self.source)
        for req in self.plan["variants"]:
            req["fee_bp"] = "15"
        with patch.object(variants, "run", wraps=variants.run) as called:
            new = batch.run(self.root, self.plan, **self.source)
            self.assertEqual(called.call_count, 2)
        self.assertNotEqual(new[0], old[0])

    def test_blocked_batch_and_fresh_root(self):
        self.assertEqual(batch.saved(self.root), [])
        for req in self.plan["variants"]:
            req["portfolio"]["weights"] = {"GAP":"100"}
        result = batch.run(self.root, self.plan, expected_provenance=None, **self.source)
        for report in result[2]:
            self.assertEqual(report["state"], "BLOCKED")
            self.assertNotIn("result", report)
        self.assertEqual(batch.reopen(self.root, result[0]), result)

    def test_case_swap_rejected(self):
        result = batch.run(self.root, self.plan, **self.source)
        first, second = sorted((self.root / "batches" / "cases").glob("*.json"))
        first.write_bytes(second.read_bytes())
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            batch.run(self.root, self.plan, **self.source)
        self.assertEqual(batch.reopen(self.root, result[0]), result)
