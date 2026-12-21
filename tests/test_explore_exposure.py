import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab import explore_exposure as study


class ExposureFreezeTests(unittest.TestCase):
    def test_changed_terms_fail_before_scoring(self):
        policy = dict(transfer_sha256="a"*64, costs_bp=[5, 15])
        frozen = dict(policy=dict(policy, costs_bp=[5]), creator=dict(dirty=False),
                      frozen_utc="2026-12-21T00:00:00+00:00")
        with patch.object(study, "_prepare", return_value=policy):
            with self.assertRaisesRegex(ValueError, "Changed P57 policy"):
                study._evaluate(Path("."), frozen)

    def test_replay_binds_result_digest(self):
        with patch.object(study.explore_variants, "_folder"), patch.object(study, "_get",
                return_value={"plan_sha256":"a"*64}), patch.object(study, "_packet", return_value={}):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                study.replay(Path("."), "b"*64)


    def test_independent_attribution(self):
        from quantlab.exposure_verify import verify_attribution
        accounts, reports = {}, {}
        for k, r, w in (("strategy", "0.1", "11000"), ("matched", "0", "10000"),
                        ("monthly", "-0.1", "9000")):
            accounts[k] = [dict(date="2017-01-03", net_return=r), dict(date="2018-01-02", net_return="0")]
            reports[k] = dict(ending_wealth_usd=w, years={"2017": r, "2018": "0"})
        a = study.attribute(accounts, reports)
        verify_attribution(accounts, a)
        for key in ("timing_log_gap", "exposure_log_gap", "annual_log_gap", "omit_year_gap", "annual_volatility"):
            section = a[key]
            target, field = (section, next(iter(section))) if isinstance(section, dict) else (a, key)
            with self.subTest(key=key), patch.dict(target, {field:"1"}), self.assertRaises(ValueError):
                verify_attribution(accounts, a)

    def test_log_attribution_and_omissions(self):
        from math import log
        years = {"2017":"0.1", "2018":"-0.2"}
        strategy = dict(ending_wealth_usd="8800", years=years)
        matched = dict(ending_wealth_usd="10000", years=dict.fromkeys(years, "0"))
        reports = dict(strategy=strategy, matched=matched, monthly=dict(ending_wealth_usd="10500"))
        accounts = {k: [dict(net_return="0"), dict(net_return="0.01")] for k in reports}
        a = study.attribute(accounts, reports)
        self.assertAlmostEqual(float(a["omit_year_gap"]["2018"]), log(1.1))
        self.assertAlmostEqual(float(a["exposure_log_gap"]), -log(1.05))
        self.assertAlmostEqual(float(a["annual_volatility"]["strategy"]), 0.01*126**0.5)
        strategy["ending_wealth_usd"] = "8900"
        with self.assertRaisesRegex(ValueError, "attribution"):
            study.attribute(accounts, reports)
