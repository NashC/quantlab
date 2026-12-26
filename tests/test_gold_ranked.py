import unittest

import duckdb

from quantlab.gold_lab import targets, validate
from quantlab.gold_member_screen import plans


class RankedStrategies(unittest.TestCase):
    def test_filters_match_control_before_ranking(self):
        p=dict(next(plans()),min_adv=100,max_vol_pct=30,count=1)
        with duckdb.connect() as db:
            db.execute("""create table gold as select 'US' market,'Common Stock' asset_class,
                       'USD' currency,'' cash_flag,true us_member,1 isin_lines,1 k,
                       '2020-01-02' signal,'2020-01-03' fill,* from (values
                       (1,'A',100,0.30,0.1),(2,'B',110,0.29,0.2),
                       (3,'C',99,0.20,0.3),(4,'D',110,0.31,0.4),
                       (5,'E',null,0.10,0.5)) t(id,code,adv,volatility_63,momentum_63)""")
            book=targets(db,p,["2020-01-02","2020-01-03"],[1])
            self.assertEqual(book["equal"][1],[(1,"A",2),(2,"B",2)])
            self.assertEqual(book["momentum_63"][1],[(2,"B",2)])

    def test_strict_plan_and_discovery_boundary(self):
        meta={"markets":{"US":{"choices":[["Common Stock","USD"]]}}}
        rows=list(plans())
        self.assertEqual(len(rows),24)
        for p in rows:
            self.assertTrue(p["members"] and not p["estimate"] and p["end"]<=2020)
            validate(p,meta)
            validate(dict(p,weighting="risk_parity"),meta)
        for change in (dict(rule=[],weighting="risk_parity"),dict(min_adv=True),dict(min_adv=float("inf")),dict(max_vol_pct=float("nan")),
                       dict(weighting="equal"),dict(weighting="risk_parity",rule="inverse_volatility")):
            with self.assertRaises(ValueError):
                validate(dict(rows[0],**change),meta)
