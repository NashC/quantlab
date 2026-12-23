from unittest import TestCase

import numpy as np

from quantlab.etf_loss import attribute, episode, group


class LossTests(TestCase):
    def test_latest_peak_first_trough_first_recovery(self):
        self.assertEqual(episode([11000,11000,9000,9000,11000,12000]), (2,3,5))
        self.assertEqual(episode([9995,8000,9999]), (0,2,None))
        self.assertEqual(episode([10001,10002]), (0,0,None))

    def test_switch_at_close_peak_fee_excluded(self):
        def fill(day, a, b):
            return dict(fill=day, fee=(abs(a)+abs(b))*.001,
                        positions=[dict(symbol="A",trade=a),dict(symbol="B",trade=b)])
        days = ["2024-01-29","2024-01-30","2024-01-31","2024-02-01","2024-02-02"]
        # Buy A for 5000, gain 1000, lose 600 then switch to B and lose 800.
        base = dict(days=days, fills=2, rebalances=[fill(days[0],5000,0),fill(days[2],-5400,4000)],
                    wealth=dict(strategy=[9995,10995,10385.6,9585.6,11185.6]))
        r = np.array([[.2,0],[-.1,.9],[.9,-.2],[0,.5]])
        meta = dict.fromkeys("AB",dict(classification_review="unreviewed"))
        result = attribute(["A","B"],r,base,.001,meta)
        self.assertEqual(result["recovered"],days[-1])
        self.assertEqual(result["months"],{"2024-01":-609.4,"2024-02":-800.})
        self.assertAlmostEqual(result["monthly_funds"]["2024-01"]["B"],-4.)
        self.assertAlmostEqual(result["funds"][0]["net"],-804.)
        self.assertAlmostEqual(sum(x["points"] for x in result["funds"]),-100*result["drawdown"])
        base["wealth"]["strategy"][-1] += .01
        with self.assertRaises(ValueError):
            attribute(["A","B"],r,base,.001,meta)

    def test_inverse_and_amplified_do_not_double_count(self):
        item = dict(classification_review="issuer_review",direction="inverse",leverage="amplified")
        self.assertEqual(group(item),"inverse including leveraged inverse")
        self.assertEqual(group(dict(item,classification_review="unreviewed")),"other or unreviewed")
