from decimal import Decimal as D
from fractions import Fraction
from math import sqrt
from unittest import TestCase

from quantlab import studio_defense as defense


class DefenseTests(TestCase):
    def setUp(self):
        self.weights = dict(AAA=D(".5"), BBB=D(".25"), BIL=D(".25"))
        self.spec = dict(symbols=["AAA","BBB"], defense="trend", lookback=63)
        self.index = 65
        self.panel = {s:[dict(total_index="100") for _ in range(66)] for s in self.weights}

    def factors(self):
        return {s:[Fraction(b["total_index"])/Fraction(a["total_index"])
                   for a,b in zip(rows,rows[1:])] for s,rows in self.panel.items()}

    def check(self):
        output = defense.apply(self.panel,self.weights,self.index,self.spec)
        defense.audit(output,self.weights,self.spec,self.factors(),1,64)
        self.assertEqual(sum(output.values()),1)
        return output

    def test_untriggered_overlay_cannot_move_one_unit(self):
        self.spec.update(defense="volatility", target_pct=10)
        output = self.check()
        output["AAA"] -= D("1e-24")
        output["BIL"] += D("1e-24")
        with self.assertRaisesRegex(ValueError,"defense mismatch"):
            defense.audit(output,self.weights,self.spec,self.factors(),1,64)

    def test_moving_average_basket_and_fill_exclusion(self):
        cash = dict(AAA=0,BBB=0,BIL=1)
        self.assertEqual(self.check(),cash)
        # A falling series with a late rebound still beats its moving average.
        for row in self.panel["AAA"][2:64]:
            row["total_index"]="60"
        self.panel["AAA"][64]["total_index"]="70"
        self.assertEqual(self.check(),self.weights)
        self.panel["AAA"][65]["total_index"]="1"
        self.assertEqual(self.check(),self.weights)
        self.panel["BIL"][64]["total_index"]="50"
        self.assertEqual(self.check(),cash)
        with self.assertRaisesRegex(ValueError,"mismatch"):
            defense.audit(self.weights,self.weights,self.spec,self.factors(),1,64)

    def test_annualized_sample_and_residual(self):
        self.spec.update(defense="volatility",target_pct=10)
        self.assertEqual(self.check(),self.weights)
        self.panel["AAA"][64]["total_index"]="120"
        # One 10% basket gain in 63 observations gives 20% annual volatility.
        trimmed = self.check()
        self.assertAlmostEqual(trimmed["AAA"],D(".25"),places=22)
        self.assertAlmostEqual(trimmed["BBB"],D(".125"),places=22)
        self.assertAlmostEqual(trimmed["BIL"],D(".625"),places=22)
        self.panel["AAA"][65]["total_index"]="9999"
        self.assertEqual(self.check(),trimmed)
        with self.assertRaisesRegex(ValueError,"mismatch"):
            defense.audit(self.weights,self.weights,self.spec,self.factors(),1,64)
        trimmed["AAA"] += D("1e-24")
        trimmed["BIL"] -= D("1e-24")
        with self.assertRaisesRegex(ValueError,"mismatch"):
            defense.audit(trimmed,self.weights,self.spec,self.factors(),1,64)
        self.spec["target_pct"]=50
        self.assertEqual(self.check(),self.weights)

    def test_nontrivial_window_and_no_leverage(self):
        self.spec.update(defense="volatility",target_pct=5)
        for i,row in enumerate(self.panel["AAA"]):
            row["total_index"] = str(100+10*(i%2))
        moves = [.05 if i%2 else -.5/11 for i in range(2,65)]
        mean = sum(moves)/len(moves)
        annual = sqrt(252*sum((r-mean)**2 for r in moves)/62)
        self.assertAlmostEqual(float(self.check()["AAA"]),.5*.05/annual)
        self.weights=dict(AAA=D(0),BBB=D(0),BIL=D(1))
        self.assertEqual(self.check(),self.weights)

    def test_invalid_windows_and_targets(self):
        with self.assertRaises(ValueError):
            defense.apply(self.panel,self.weights,63,self.spec)
        with self.assertRaises(ValueError):
            defense.audit(self.weights,self.weights,self.spec,self.factors(),1,63)
        for invalid in (True,0,51,1.2):
            self.spec.update(defense="volatility",target_pct=invalid)
            with self.assertRaises(ValueError):
                self.check()

    def test_schedule_keeps_passive_controls_and_tamper_is_blocked(self):
        from quantlab import rotation_audit, rotation_dates, rotation_rules
        spec = dict(self.spec, schema=1, equities=["AAA"], equity_cap_pct=35,
                    frequency="quarterly", start_year=2024, end_year=2024,
                    top_n=2, fee_bp=5, allocation="equal")
        days = rotation_dates.sessions(spec)
        panel = {s: [dict(date=day, close=str(100+i%period),
                          total_index=str(100+i%period), cash="0", split="1")
                     for i,day in enumerate(days)]
                 for s,period in (("AAA", 7), ("BBB", 5), ("BIL", 1))}
        controls = rotation_rules.build(panel,dict(spec,defense="none"))
        entry = rotation_dates.entry(spec)
        for settings in (spec,dict(spec,defense="volatility",target_pct=1)):
            orders = rotation_rules.build(panel,settings)
            for label in ("monthly","benchmark"):
                self.assertEqual(orders[label],controls[label])
            rotation_audit.schedules(panel,settings,orders,entry)
            orders["strategy"][entry] = dict(AAA=D(0), BBB=D(1), BIL=D(0))
            with self.assertRaisesRegex(ValueError,"defense mismatch"):
                rotation_audit.schedules(panel,settings,orders,entry)
