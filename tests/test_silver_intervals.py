import unittest

from quantlab.silver_intervals import bridge


class IntervalChecks(unittest.TestCase):
    def setUp(self):
        self.days = ["2020-01-03","2020-01-06","2020-01-07","2020-01-08"]
        self.tape = {0:(100,0),3:(110,110/105-1)}
        self.bars = {0:[100,100,9,5,False,False],1:[100,100,2,0,False,False],
                     2:[105,105,2,2,False,False],3:[110,110,9,2,False,False]}

    def check(self, events=()):
        return bridge(0,2,self.bars,self.tape,events,self.days)

    def test_flat_and_absent_require_different_successors(self):
        self.assertEqual(self.check(),("flat",1.05))
        del self.bars[1]
        self.assertIsNone(self.check()[1])
        self.bars[2][2] = 3
        self.assertEqual(self.check(),("missing",1.05))
        self.assertIsNone(self.check(["2020-01-05"])[1])

    def test_no_waiver_for_execution_or_bad_observations(self):
        for i,j,value in [(1,0,101),(1,3,10),(1,4,True),(2,1,115),(2,3,0),
                          (2,5,True),(3,0,110.01),(3,1,float("nan"))]:
            with self.subTest(i=i,j=j,value=value):
                old=self.bars[i][j]
                self.bars[i][j]=value
                self.assertIsNone(self.check()[1])
                self.bars[i][j]=old
        self.tape[3]=(110,0)
        self.assertIsNone(self.check()[1])
        del self.tape[3]
        self.assertIsNone(self.check()[1])

    def test_observation_window_and_anchors(self):
        self.assertIsNone(self.check([self.days[0]])[1])
        self.assertIsNone(self.check([self.days[-1]])[1])
        self.assertIsNone(bridge(0,2,self.bars,self.tape,[],self.days[:3])[1])
        self.tape[3]=(110,None)
        self.assertIsNone(self.check()[1])

    def test_compound_opt_in_rechecks_each_resumed_trade(self):
        days=[f"2020-01-0{i}" for i in range(1,7)]
        tape={0:(100,0),5:(110,110/105-1)}
        bars={0:self.bars[0],1:self.bars[1],2:[101,101,2,1,False,False],
              3:[101,101,2,0,False,False],4:self.bars[2],5:self.bars[3]}
        self.assertIsNone(bridge(0,4,bars,tape,[],days)[1])
        self.assertEqual(bridge(0,4,bars,tape,[],days,compound=True),("compound",1.05))
        bars[3][1]=100
        self.assertIsNone(bridge(0,4,bars,tape,[],days,compound=True)[1])
        bars[2][1]=100
        self.assertIsNone(bridge(0,4,bars,tape,[],days,compound=True)[1])

    def test_no_bridge_can_replace_a_strict_observation(self):
        self.tape[1]=(100,0)
        self.assertEqual(self.check(),("strict overlap",None))
