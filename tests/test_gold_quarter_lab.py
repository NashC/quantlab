import unittest

from quantlab.gold_quarter_lab import select, simulate


class QuarterLab(unittest.TestCase):
    def setUp(self):
        self.picks=[dict(id=1,code="A",momentum_63=.4),dict(id=2,code="B",momentum_63=.2)]
        self.tape={(1,0):.5,(1,1):.1,(1,2):0,(2,1):.9,(2,2):0}

    def test_selection_uses_no_future_coverage(self):
        self.assertEqual(select(self.picks,"momentum_63",1)[0]["id"],1)
        del self.tape[1,0]
        self.assertEqual(select(self.picks,"momentum_63",1)[0]["id"],1)
        self.assertIn("block",simulate(self.picks,0,2,self.tape,{},"cash"))

    def test_missing_entry_never_chased_or_reweighted(self):
        result=simulate(self.picks,0,2,self.tape,{},"cash")
        self.assertEqual(result["cash"],["B"])
        self.assertAlmostEqual(result["net"],1.05/1.00025-1)
        self.assertIn("block",simulate(self.picks,0,2,self.tape,{},"strict"))

    def test_supplements_cannot_execute_or_mark_a_final_exit(self):
        self.tape[2,0]=0
        del self.tape[2,1]
        marks={(2,1):.05,(2,2):.01}
        self.assertIn("block",simulate(self.picks,0,2,self.tape,marks,"cash"))
        self.assertAlmostEqual(simulate(self.picks,0,2,self.tape,marks,"gross")["net"],1.075/1.0005-1)
        del self.tape[2,2]
        self.assertIn("block",simulate(self.picks,0,2,self.tape,marks,"gross"))
