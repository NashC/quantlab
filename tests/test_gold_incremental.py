from unittest import TestCase

from quantlab.gold_incremental import QualificationIndex


class IncrementalTests(TestCase):
    def setUp(self):
        selected = [[i,str(i)] for i in range(10)]
        rows = []
        for i in range(2):
            tape = {key:[0,None if key==0 else 0,0]+([0] if i==0 else []) for key in range(11)}
            rows.append(dict(days=[str(j+i*3) for j in range(3)],tape=tape,picks={"rank":selected}))
        self.index=QualificationIndex(dict(snapshot="a",batch="b",funds={"SPY":10},quarters=rows,
                                           windows=[dict(rule="rank",ready=0)]))

    def test_update_and_revoke(self):
        ix=self.index
        self.assertEqual(ix.update(ix.release,{(0,"1")}),2)
        self.assertEqual(ix.ready,{("rank",0,0)})
        self.assertEqual(ix.update(ix.release,{(0,"1")}),0)
        ix.update(ix.release,{(0,"1"),(0,"4")})
        self.assertEqual(len(ix.ready),3)
        ix.update(ix.release,{(0,"4")})
        self.assertEqual(ix.ready,{("rank",1,1)})

    def test_reject_other_snapshots_and_orders(self):
        ix=self.index
        with self.assertRaises(ValueError):
            ix.update(("a","other"),{(0,"1")})
        with self.assertRaises(ValueError):
            ix.update(ix.release,{(0,"0")})
        self.assertFalse(ix.ready)

    def test_remaining_counts_exact_pairs_without_double_counting(self):
        ix=self.index
        original=ix.remaining()
        self.assertEqual((original["ready"],original["singles"],original["pairs"]),(0,2,1))
        ix.update(ix.release,{(0,"1")})
        revised=ix.remaining()
        self.assertEqual((revised["ready"],revised["singles"],revised["pairs"]),(1,2,0))
        self.assertEqual(revised["rows"],[dict(cells=[(0,"4")],windows=2,interior=True)])
        ix.update(ix.release,[])
        self.assertEqual(ix.remaining(),original)
