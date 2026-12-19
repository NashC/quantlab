from decimal import Decimal, localcontext
import unittest

from quantlab import blend_sensitivity as study


def accounts():
    values = dict(blend="0.06", equal="0.08", relative_105="0.07", relative_126="0.01",
                  relative_147="0.09", omit_105="0.02", omit_126="0.04", omit_147="0.07")
    return {k: {s: dict.fromkeys(study.METRICS, v) for s in study.SCENARIOS} for k, v in values.items()}


class SensitivityTests(unittest.TestCase):
    def test_native_units_sign_and_distinct_cases(self):
        data = accounts()
        data["blend"]["monthly"]["cagr"] = "-0.01"
        data["equal"]["delay"]["turnover"] = "12.4"
        data["blend"]["cost15"]["cost_usd"] = "1234.56789"
        with localcontext(prec=3):
            result = study.evaluate(data)
        self.assertEqual(result["monthly"]["max_drawdown"], dict(
            single_range="0.08", omission_range="0.05", max_shift="0.04", vs_equal="-0.02"))
        self.assertEqual(result["monthly"]["cagr"]["max_shift"], "0.08")
        self.assertEqual(result["monthly"]["cagr"]["vs_equal"], "-0.09")
        self.assertEqual(result["delay"]["turnover"]["vs_equal"], "-12.34")
        self.assertEqual(result["cost15"]["cost_usd"]["vs_equal"], "1234.48789")

    def test_identical_omissions_can_all_disagree_with_blend(self):
        data = accounts()
        for key in study.OMISSIONS:
            data[key]["delay"]["max_drawdown"] = "0.12"
        row = study.evaluate(data)["delay"]["max_drawdown"]
        self.assertEqual(Decimal(row["omission_range"]), 0)
        self.assertEqual(row["max_shift"], "0.06")

    def test_invalid_or_incomplete(self):
        for metric, value in (("cagr", "NaN"), ("turnover", "-1"), ("cost_usd", "Infinity"),
                              ("max_drawdown", "1.01"), ("cagr", 0.5), ("cost_usd", "bad")):
            data = accounts()
            data["omit_147"]["delay"][metric] = value
            with self.assertRaises(ValueError):
                study.evaluate(data)
        data = accounts()
        del data["equal"]["monthly"]
        with self.assertRaises(ValueError):
            study.evaluate(data)
        del data["equal"]
        with self.assertRaises(ValueError):
            study.evaluate(data)
