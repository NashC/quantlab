import unittest

from quantlab.gold_calendar_screen import screen
from quantlab.gold_supplements import intervals


class RecoveryTests(unittest.TestCase):
    def test_low_activity_is_a_flag_not_a_closure(self):
        self.assertEqual(list(screen([40]*10+[2]+[40]*10)), [(10,2,40)])
        self.assertEqual(list(screen([9]*10+[0]+[9]*10)), [])

    def test_both_intervals_required(self):
        quotes={0:(10,1),1:(11,1),2:(12,1)}
        left=(10,5,9,1,False,False)
        mid=(11,5.5,2,0,False,False)
        right=(12,6,2,2,False,False)
        a,b=intervals(quotes,range(3),(left,mid,right))
        self.assertAlmostEqual((1+a)*(1+b),1.2)
        for bad in [((10,5,9,float("nan"),False,False),mid,right),(left,None,right),(left,mid,(12,7,2,2,False,False)),
                    (left,(10,5,2,0,False,False),right)]:
            with self.assertRaises(ValueError):
                intervals(quotes,range(3),bad)
        with self.assertRaises(ValueError):
            intervals({**quotes,1:(11,0)},range(3),(left,mid,right))
