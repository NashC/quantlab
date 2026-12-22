from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from quantlab import archive_matrix, archive_review, rotation_dates
from quantlab.codec import digest


class ReviewTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.rows = dict(AAA=[], BBB=["Insufficient price rows including warm-up (4 of 504)"],
                         CCC=["1 missing sessions starting 2024-01-03",
                              "2 duplicate sessions starting 2024-03-04",
                              "2024-04-02 Invalid splits terms or units"],
                         DDD=["2024-07-01 Invalid splits terms or units", "2 additional issues"])

    def save(self, rows, checkpoint=1, year=2025, schema=1):
        window = dict(start_year=year, end_year=year)
        days = rotation_dates.sessions(window)
        instruments = [dict(code=k, reasons=v, state="BLOCKED" if v else "READY",
                            warnings=[] if v else ["Empty dividends"]) for k, v in rows.items()]
        symbols = sorted(k for k, v in rows.items() if not v)
        data = bytes(8 * schema * (len(days)-1) * len(symbols))
        self.blob = self.folder / (digest(data)+".bin")
        self.blob.write_bytes(data)
        self.blob.chmod(0o600)
        return archive_matrix._put(self.folder, dict(schema=schema, window=window, days=days,
            instruments=instruments, symbols=symbols, source=dict(checkpoint=checkpoint, pin=None),
            blob=digest(data), research_authorized=False))

    def test_overlap_truncation_and_reversibility(self):
        old = self.save(self.rows)
        new = self.save(dict(self.rows, AAA=["Missing listing ISIN"], BBB=[]))
        report = archive_review.review(self.folder, new, old)
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["newly_eligible"], ["BBB"])
        self.assertEqual(report["newly_excluded"], ["AAA"])
        self.assertEqual(report["previous"]["excluded"], 3)
        self.assertEqual(report["current"]["eligible_with_warnings"], 1)
        counts = {g["cause"]: (g["affected"], g["sole_reported_cause"])
                  for g in report["previous"]["groups"]}
        self.assertEqual(counts, {"price coverage including warm-up": (1, 1),
            "session calendar": (1, 0), "corporate actions": (2, 0), "truncated evidence": (1, 0)})
        self.assertEqual(archive_review.review(self.folder, old, new)["current"], report["previous"])

    def test_price_shortfall_is_distinct_from_missing_identity(self):
        rows = dict(AAA=["Insufficient price rows including warm-up (0 of 1509)"],
                    BBB=["Insufficient price rows including warm-up (1508 of 1509)"],
                    CCC=["Missing listing ISIN"])
        report = archive_review.review(self.folder, self.save(rows))
        self.assertEqual({g["cause"] for g in report["current"]["groups"]},
                         {"no price rows in window", "one price row short including warm-up",
                          "Missing listing ISIN"})

    def test_opt_in_full_lists_across_cache_formats(self):
        rows = {f"A{i}": ["Insufficient price rows including warm-up (1508 of 1509)"]
                for i in range(7)}
        old = self.save(dict(rows, ETF=[]))
        new = self.save(dict(rows, ETF=[]), schema=2)
        self.assertNotIn("codes", archive_review.review(self.folder,new)["current"]["groups"][0])
        report = archive_review.review(self.folder,new,old,include_codes=True)
        self.assertEqual(report["current"],report["previous"])
        self.assertEqual(report["current"]["groups"][0]["codes"],sorted(rows))

    def test_deterministic_examples(self):
        rows = {f"A{i}": [f"{i} missing sessions starting 2024-02-02"] for i in range(1, 12)}
        a = archive_review.review(self.folder, self.save(rows))["current"]
        b = archive_review.review(self.folder, self.save(dict(reversed(rows.items()))))["current"]
        self.assertEqual(a, b)
        self.assertEqual(len(a["groups"][0]["sample"]), 3)

    def test_refuse_mixed_scans_and_damaged_bytes(self):
        current = self.save(self.rows)
        for other in [self.save(self.rows, checkpoint=2), self.save(self.rows, year=2024),
                      self.save(dict(self.rows, EEE=[]))]:
            with self.assertRaisesRegex(ValueError, "same source|Different ETF"):
                archive_review.review(self.folder, current, other)
        self.save(self.rows)
        self.blob.write_bytes(b"X" * self.blob.stat().st_size)
        with self.assertRaisesRegex(ValueError, "Changed return cache"):
            archive_review.review(self.folder, current)
