from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

import duckdb

from quantlab.gold_inventory import inventory
from quantlab.gold_lab import _interval, fingerprint


class MarketInventoryTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.tape=self.root/"US.parquet"
        self.manifest=self.root/"execution.json"
        with duckdb.connect() as db:
            db.sql("""select 'US' market,id,1 k,0 volatility_63,'ETF' asset_class,'USD' currency,
               date '2020-01-02' as fill,
               case when id=7 then date '2020-01-02' else date '2019-12-31' end as signal,
               case when id=3 then 'hold' else '' end cash_flag,
               case when id=4 then '' else 'US1234567890' end isin,
               case when id=5 then 2 else 1 end isin_lines
               from range(1,9) t(id)""").write_parquet(str(self.root/"gold.parquet"))
            db.sql("""select * from (values (1,1,10,0),(6,1,0,0),(8,1,2,0),(8,1,2,0))
                       t(id,i,px,ret)""").write_parquet(str(self.tape))
        self.manifest.write_text(json.dumps(dict(signals=fingerprint(self.root/"gold.parquet"),
            markets={"US":dict(days=["2019-12-31","2020-01-02"],sha256=fingerprint(self.tape)),
                     "TO":{}})))
        patcher=patch("quantlab.gold_inventory.PARENT",fingerprint(self.manifest))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_future_failure_never_removes_a_rank(self):
        result=inventory(self.root)
        self.assertEqual(result["absent"],["TO"])
        t=result["totals"]
        self.assertEqual([t[k] for k in ("observed","eligible","priced","missing","invalid","duplicates")],
                         [8,4,1,1,1,1])
        self.assertEqual([t[k] for k in ("cash","identity","multiple","calendar_errors")],[1]*4)
        self.assertEqual(result["automatic_repairs"],0)
        result["markets"][0]["months"].clear()
        self.assertTrue(inventory(self.root)["markets"][0]["months"])
        self.tape.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            inventory(self.root)

    def test_cache_is_immutable_and_duplicate_is_rejected(self):
        digest=fingerprint(self.tape)
        args=(None,self.tape,digest,[1],1,1)
        _interval(*args)[1].clear()
        self.assertEqual(_interval(*args)[1][1],(0,10))
        with self.assertRaises(ValueError):
            _interval(None,self.tape,digest,[8],1,1)

    def test_alternating_scopes_do_not_share_candidates(self):
        from quantlab.gold_lab import targets
        with duckdb.connect() as db:
            db.execute("""create temp table gold as
                select 'US' market,'ETF' asset_class,unit currency,'' cash_flag,
                false us_member,1 isin_lines,1 k,id,unit code,0.1 momentum_63,
                0.2 volatility_63,date '2019-12-31' as signal,date '2020-01-02' as fill
                from (values ('USD',1),('EUR',2)) t(unit,id)""")
            for currency,expected in [("USD",1),("EUR",2),("USD",1)]:
                p=dict(market="US",asset="ETF",currency=currency,members=False,
                       unique=True,symbols="",count=1,rule="momentum_63",control="volatility_63")
                book=targets(db,p,["2019-12-31","2020-01-02"],[1])
                self.assertEqual(book[p["rule"]][1],[(expected,currency,1)])
