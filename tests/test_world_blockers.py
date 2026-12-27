import unittest
from quantlab.world_blockers import diagnose,summarize


class WorldCoverage(unittest.TestCase):
    def test_ceiling_only_for_pure_interior_gaps(self):
        first=("absent",1,2)
        rows=[dict(status="blocked",legs=[[first],[first]],local_complete=True),
              dict(status="blocked",legs=[[first],[("ended",1,3)]],local_complete=False),
              dict(status="added",legs=[[],[]],local_complete=False)]
        summary=summarize(rows)
        self.assertEqual(summary["isolated"],{"absent":1})
        self.assertEqual(summary["overlap"]["absent"],2)
        self.assertEqual(summary["counts"]["protected"],1)
        self.assertEqual(summary["counts"]["lost"],1)
        self.assertEqual(summary["counts"]["gained"],1)

    def test_cash_never_overrides_entry_boundary_or_exit(self):
        p=dict(start=2020,end=2020,asset="ETF",currency="EUR",frequency="monthly",count=1)
        days=["2019-12-31"]+[f"2020-{m:02}-{d:02}" for m in range(1,13) for d in (2,3)]
        scope=dict(days=days,last={"7":23})
        ranks={("ETF","EUR",a):[(1,2,7)] for a in range(1,24,2)}
        duplicate={i:rows*2 for i,rows in ranks.items()}
        with self.assertRaisesRegex(ValueError,"Repeated holding"):
            diagnose(dict(p,count=2),scope,duplicate,{},set(),{})
        traded={7:set(range(1,25))-{2,3,24}}
        for leg in diagnose(p,scope,ranks,traded,{(7,i) for i in (2,3,24)},{}):
            self.assertEqual(leg,{("entry",7,3),("boundary",7,3),("ended",7,24)})
