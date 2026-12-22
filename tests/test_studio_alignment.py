from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from quantlab import studio_alignment as align


class AlignmentTests(TestCase):
    def test_union_and_holiday_carry(self):
        result = align.rehearse({"2025-06-30":10000,"2025-07-02":0}, fee_bp=0)
        self.assertFalse(result["research_authorized"])
        self.assertFalse(result["performance_enabled"])
        self.assertEqual((len(result["rows"]), result["joint_closes"]), (257,244))
        rows = {r["day"]:r for r in result["rows"]}
        for row in rows.values():
            cutoff = datetime.fromisoformat(row["cutoff_utc"])
            for market in ("xtse","xnys"):
                age = (cutoff-datetime.fromisoformat(row[market+"_utc"])).total_seconds()
                self.assertGreaterEqual(age,0)
                self.assertEqual(row[market+"_age_seconds"],age)
        self.assertEqual(rows["2025-07-01"]["xtse_age_seconds"],86400)
        self.assertEqual(rows["2025-07-01"]["fx_age_seconds"],87300)
        self.assertEqual(float(rows["2025-07-01"]["combined_usd"]),17000)
        self.assertEqual(float(rows["2025-07-02"]["combined_usd"]),17500)
        self.assertEqual(rows["2025-07-02"]["signal_for_fill"],"2025-06-30")
        self.assertEqual(rows["2025-07-03"]["xnys_age_seconds"],10800)
        self.assertEqual(rows["2025-07-04"]["xnys_age_seconds"],97200)
        self.assertEqual(rows["2025-07-07"]["signal_for_fill"],"2025-07-02")

    def test_signal_boundaries(self):
        for day in ("2025-07-01","2025-07-03","2025-07-04","2025-12-31"):
            with self.assertRaisesRegex(ValueError,"simultaneous"):
                align.rehearse({day:5000})

    def test_reject_missing_or_late_marks(self):
        source = align.studio_fx.rehearse({})
        with patch.object(align.studio_fx,"rehearse",return_value=source):
            original = source["rows"][1]["observed_utc"]
            source["rows"][1]["observed_utc"]=source["rows"][0]["observed_utc"]
            with self.assertRaisesRegex(ValueError,"stale"):
                align.rehearse({})
            source["rows"][1]["observed_utc"]=original
            source["rows"][1]["available_utc"]=source["rows"][2]["close_utc"]
            with self.assertRaisesRegex(ValueError,"Late"):
                align.rehearse({})
            source["rows"].pop(1)
            with self.assertRaisesRegex(ValueError,"Missing"):
                align.rehearse({})

    def test_no_fill_at_mismatched_close(self):
        result = align.rehearse({"2025-07-02":10000}, fee_bp=100)
        rows = {r["day"]:r for r in result["rows"]}
        self.assertEqual(float(rows["2025-07-04"]["xtse_mark_usd"]),7500)
        self.assertAlmostEqual(float(rows["2025-07-07"]["xtse_mark_usd"]),7500/1.01)
