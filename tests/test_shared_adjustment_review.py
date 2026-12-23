from unittest import TestCase

from quantlab import shared_adjustment_review as shared


def price(day, close, adjusted, cash=0):
    return dict(date=day, close=str(close), adjusted_close=str(adjusted), cash=str(cash), split="1")


class ClusterTests(TestCase):
    def test_closed_weekday_hypothesis(self):
        day = "2023-06-20"
        terms = [price("2023-06-16",100,85),price(day,90,81,5)]
        result = shared.inspect(terms,{day:"cash_date"})
        self.assertTrue(result["models"]["after_closure"]["passes"])
        self.assertTrue(result["models"]["current"]["passes"])
        self.assertFalse(result["models"]["prior"]["passes"])
        self.assertEqual(result["cash_tests"]["closure"],1)
        self.assertFalse(shared.closed_weekday("2023-06-09","2023-06-12"))
        self.assertEqual(shared.summarize({"A":result})["shared_dates"],0)
        summary = shared.summarize({"A":result,"B":result})
        self.assertEqual(summary["shared_histories"],2)
        self.assertEqual(summary["clusters"][0]["current_close_fit"],2)
        with self.assertRaisesRegex(ValueError,"changed"):
            shared.inspect(terms,{})

    def test_missing_trading_day_cannot_be_inferred_as_holiday(self):
        with self.assertRaisesRegex(ValueError,"continuous"):
            shared.inspect([price("2023-06-20",100,85),price("2023-06-22",90,81,5)])

    def test_ordinary_day_and_cumulative_drift(self):
        day = "2023-06-21"
        result = shared.inspect([price("2023-06-20",100,85),price(day,90,81,5)],{day:"cash_date"})
        self.assertFalse(result["models"]["after_closure"]["passes"])
        self.assertTrue(result["models"]["current"]["passes"])
        drift = shared.inspect([price("2023-06-20",100,100),price(day,100,100.009),
                                price("2023-06-22",100,100.018)],{})
        self.assertFalse(drift["models"]["current"]["passes"])

    def test_reversal_is_diagnostic_only(self):
        terms = [price("2023-06-20",100,100),price("2023-06-21",99,100),price("2023-06-22",101,101)]
        days = {t["date"]:"no_recorded_action" for t in terms[1:]}
        rows = shared.inspect(terms,days)["breaches"]
        self.assertTrue(rows["2023-06-21"]["flat_adjusted"])
        self.assertTrue(rows["2023-06-21"]["reverses_next_session"])
        self.assertFalse(rows["2023-06-22"]["reverses_next_session"])
        with self.assertRaisesRegex(ValueError,"share basis"):
            shared.inspect([terms[0],dict(terms[1],split="2",cash="1")],{})
