import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab import explore_momentum as study


class MomentumFreezeTests(unittest.TestCase):
    def test_changed_terms_fail_before_scoring(self):
        policy = dict(momentum_sha256="a"*64, costs_bp=[5, 15])
        frozen = dict(policy=dict(policy, costs_bp=[5]), creator=dict(dirty=False),
                      frozen_utc="2026-12-21T00:00:00+00:00")
        with patch.object(study, "_prepare", return_value=policy):
            with self.assertRaisesRegex(ValueError, "Changed P56 policy"):
                study._evaluate(Path("."), frozen)

    def test_replay_binds_result_digest(self):
        with patch.object(study.explore_variants, "_folder"), patch.object(study, "_get",
                return_value={"plan_sha256":"a"*64}), patch.object(study, "_packet", return_value={}):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                study.replay(Path("."), "b"*64)
