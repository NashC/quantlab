import unittest
from quantlab.gold_event_expansion import normalize, settlement_signal
from quantlab.gold_event_intake import table


class Expansion(unittest.TestCase):
    def test_units_and_scenarios(self):
        self.assertEqual(normalize(100,52,2)["converted_return"],.04)
        self.assertEqual(normalize(5,21,.25)["prior_in_new_units"],20)
        for factor in [0,-1,float("nan")]:
            with self.assertRaises(ValueError):
                normalize(100,52,factor)

    def test_debt_and_payment_instructions(self):
        self.assertEqual(settlement_signal("Interest payment date"),"debt context")
        self.assertEqual(settlement_signal("Paying agent appointed"),"payment process only")
        self.assertEqual(settlement_signal("holders paid on"),"payment language needs review")

    def test_capture_dates_and_conflicts(self):
        text="Dividend | Ex Div Date | Pay Date\n$0.20 | 2020-01-01 | 2020-02-01\n"
        self.assertEqual(table(text+"$1 | 2021-01-01 | 2021-01-02"),{"2020-01-01":("0.20","2020-02-01")})
        with self.assertRaises(ValueError):
            table(text+"$0.25 | 2020-01-01 | 2020-02-01")
        with self.assertRaises(ValueError):
            table(text.replace("Ex Div","Record"))

    def test_queue_groups_requests_by_source(self):
        from quantlab.gold_event_intake import queue
        report=dict(dividends=dict(remaining=[[1,"ABC","2014-01-03"],[1,"ABC","2015-01-02"]]),
                    claims=[dict(id=2,code="XYZ",day="2017-04-03",url="https://example.org/filing")])
        self.assertEqual(sorted(map(len,queue(report).values())),[1,2])

    def test_cash_without_interest_is_not_a_debt_payment(self):
        self.assertEqual(settlement_signal("paid without interest"),"payment language needs review")

    def test_special_class_is_not_silently_dropped(self):
        report=dict(dividends=dict(remaining=[[1,"BF-B","2014-03-05"]]),claims=[])
        from quantlab.gold_event_intake import queue
        self.assertIn("manual:BF-B",queue(report))

    def test_ignore_unrelated_table_before_header(self):
        text="$2 | 2018-04-04 | 2018-04-06\nDividend | Ex Div Date | Pay Date\n"
        self.assertEqual(table(text),{})
