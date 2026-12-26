from unittest import TestCase
from unittest.mock import patch

from quantlab.gold_five_year import BasketUnavailable, screen


class FiveYear(TestCase):
    def test_all_attempts_retained_and_no_return_screen(self):
        plans=[]
        def replay(studio,request):
            if request["action"]=="gold_catalog":
                return {"snapshot":"sample"}
            p=request["plan"]
            plans.append(p)
            if p["start"]==2011:
                raise BasketUnavailable("No eligible history")
            if p["rule"]=="momentum_63":
                return {"legs":[{},{"reason":"Missing holding price"}]}
            return {"legs":[{},{"orders":{"a":{"eligible":4},"b":{"eligible":3}}}]}
        with patch("quantlab.gold_five_year.dispatch",side_effect=replay):
            rows=screen(None)["rows"]
        self.assertEqual(len(rows),60)
        self.assertTrue(all(p["end"]==p["start"]+4<=2020 and p["bp"]==5
                            and p["control"]=="equal" and not p["estimate"] for p in plans))
        self.assertEqual(sum(not r["reason"] for r in rows),20)
        self.assertTrue(all((r["minimum"],r["maximum"])==(3,4)
                            for r in rows if not r["reason"]))

    def test_integrity_failure_aborts_instead_of_becoming_a_blocked_basket(self):
        with patch("quantlab.gold_five_year.dispatch",side_effect=[
                {"snapshot":"sample"},ValueError("Execution inputs changed")]):
            with self.assertRaisesRegex(ValueError,"inputs changed"):
                screen(None)
