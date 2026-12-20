import unittest

from quantlab.reset_episodes import build


class ResetEpisodeTests(unittest.TestCase):
    def test_shifted_bond_reset(self):
        shared = {"2008-01-02", "2024-08-01", "2024-11-01"}
        frozen = shared | {"2024-10-01"}
        revised = frozenset(shared | {"2024-09-03"})
        self.assertEqual(build(frozen, revised), [
            dict(start="2024-09-03", end="2024-10-01",
                 added=["2024-09-03"], skipped=["2024-10-01"], reverted=sorted(frozen))])

    def test_sparse_changes_split_only_at_shared_reset_and_keep_revised_warmup(self):
        shared = {"2008-01-02", "2018-07-02", "2018-08-01"}
        frozen = shared | {"2010-12-01", "2011-01-03", "2017-01-03"}
        revised = shared | {"2009-01-02", "2016-07-01", "2025-12-01"}
        self.assertEqual(build(frozen, revised), [
            dict(start="2011-01-03", end="2017-01-03", added=["2016-07-01"],
                 skipped=["2011-01-03", "2017-01-03"],
                 reverted=sorted(shared | {"2009-01-02", "2011-01-03", "2017-01-03", "2025-12-01"})),
            dict(start="2025-12-01", end="2025-12-01", added=["2025-12-01"], skipped=[],
                 reverted=sorted(revised - {"2025-12-01"}))])

    def test_warmup_only_and_invalid_schedules(self):
        valid = {"2008-01-02", "2011-01-03"}
        self.assertEqual(build(valid, valid | {"2008-02-01"}), [])
        for bad in (set(), list(valid), valid | {"2011-01-04"}, valid | {"2026-01-02"}):
            with self.assertRaises(ValueError):
                build(bad, valid)
            with self.assertRaises(ValueError):
                build(valid, bad)
