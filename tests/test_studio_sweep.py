from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quantlab import studio_sweep as sweep


class SweepTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.studio = SimpleNamespace(root=root, startup_provenance=dict(dirty=False))
        self.enterContext(patch.object(sweep, "_provenance", return_value=dict(dirty=False)))
        self.spec = dict(schema=1, start_year=2011, end_year=2025, symbols=["AGG","SPY"], equities=["SPY"], top_n=1, fee_bp=5,
                         equity_cap_pct=70, frequency="quarterly", allocation="equal", lookback=252)
        self.axes = dict(top_n=[1,2], allocation=["equal","risk_parity"],
                         frequency=["quarterly"], lookback=[252])
        self.policy = dict(schema=3, spec=self.spec, bundle_sha256="a"*64)
        self.check = self.enterContext(patch.object(sweep.rules, "portfolio_policy",
                                                    return_value=(self.policy, {})))

    def call(self, action, **args):
        if action != "step":
            args.update(spec=self.spec, axes=self.axes)
        return sweep.browser(self.studio, dict(action=action, **args))

    def test_qualification_and_binding(self):
        preview = self.call("preview")
        self.assertEqual(len(preview["variants"]),4)
        self.policy["bundle_sha256"]="b"*64
        with self.assertRaises(ValueError):
            self.call("freeze", check=preview["check"])
        self.check.return_value = None, dict(blockers=["ETF missing"])
        self.assertEqual(self.call("preview")["state"],"BLOCKED")

    def test_equivalent_rules_are_disclosed_before_freeze(self):
        self.axes.update(top_n=[1])
        preview=self.call("preview")
        self.assertEqual(preview["distinct"],1)
        with self.assertRaisesRegex(ValueError,"same trading rule"):
            self.call("freeze",check=preview["check"])
        self.axes.update(top_n=[2],allocation=["equal"],lookback=[63,252])
        self.assertEqual(self.call("preview")["distinct"],1)

    def test_large_grid_keeps_target_with_volatility_only(self):
        axes=dict(top_n=[1,2],allocation=["equal","inverse_volatility","risk_parity","minimum_variance"],
                  frequency=["monthly","quarterly"],lookback=[63,126,252],
                  defense=["none","trend","volatility"])
        variants=sweep.expand(dict(self.spec,defense="volatility",target_pct=8),axes)
        self.assertEqual(len(variants),144)
        for s in variants:
            self.assertEqual(s.get("target_pct"),8 if s["defense"]=="volatility" else None)

    def test_walk_never_launches_missing_cases(self):
        key=self.call("freeze",check=self.call("preview")["check"])["grid"]
        with patch.object(sweep,"_trial") as trial:
            with self.assertRaisesRegex(ValueError,"entire sweep"):
                sweep.browser(self.studio,dict(action="walk",grid=key))
            trial.assert_not_called()
        self.axes.update(frequency=["monthly","quarterly"])
        key=self.call("freeze",check=self.call("preview")["check"])["grid"]
        with self.assertRaisesRegex(ValueError,"quarterly"):
            sweep.browser(self.studio,dict(action="walk",grid=key))

    def test_invalid_grid(self):
        for override in (dict(top_n=[1,1]),dict(top_n=[True,2]),dict(allocation=["bogus"]),
                         dict(lookback=[20]),dict(frequency=[]),dict(top_n=[1,2,3,4,5,6,7,8,9,10],
                         frequency=["monthly","quarterly"])):
            with self.assertRaises(ValueError):
                sweep.expand(self.spec,dict(self.axes,**override))

    def test_failure_resume_and_tampering(self):
        key = self.call("freeze",check=self.call("preview")["check"])["grid"]
        def packet(root,folder,plan,creator):
            policy=sweep._get(folder,plan)["policy"]
            if policy["spec"]["allocation"]=="risk_parity":
                raise ValueError("Zero variance")
            return dict(plan_sha256=plan,result=dict(policy=policy,accounts={k:dict(summary={},wealth=['10000']*30) for k in ('strategy','monthly','benchmark')}))
        with patch.object(sweep.rules,"_packet",side_effect=packet) as compute, patch.object(sweep.rules,"render",return_value="HTML"):
            first=self.call("step",grid=key,index=0)
            self.assertEqual(first["state"],"COMPLETE")
            self.assertEqual(self.call("step",grid=key,index=0),first)
            self.assertEqual(self.call("step",grid=key,index=1)["state"],"FAILED")
            self.assertEqual(self.call("step",grid=key,index=1)["reason"],"Zero variance")
            self.assertEqual(compute.call_count,2)
            for i in (-1,True,4):
                with self.assertRaises(ValueError):
                    self.call("step",grid=key,index=i)
            directory=self.studio.root/"studio-grids"
            newer = dict(dirty=False, commit="new")
            self.assertEqual(sweep._step(self.studio.root,directory,key,0,newer),first)
            with self.assertRaisesRegex(ValueError,"original clean revision"):
                sweep._step(self.studio.root,directory,key,2,newer)
            (directory/(key+"-0.json")).write_bytes((directory/(key+"-1.json")).read_bytes())
            with self.assertRaisesRegex(ValueError,"Changed trial"):
                self.call("step",grid=key,index=0)
