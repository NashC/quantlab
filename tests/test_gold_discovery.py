import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from quantlab.gold_discovery import digest, ranked_signals
from quantlab.gold_review import grade, rebuild
from quantlab.gold_universe import features


class GoldDiscoveryTests(unittest.TestCase):
    def test_grade_and_overlap(self):
        yes = np.ones(4, dtype=bool)
        peer = np.array([False, True, False, False])
        result = grade(yes, yes, np.array([True, True, False, True]), yes,
                       np.array([True, True, True, False]), peer)
        self.assertEqual(result.tolist(), ["Gold", "Silver", "Silver", "Bronze"])

    def test_rebuild_pre_fill_only(self):
        days = pd.date_range("2018-01-01", periods=253)
        bars = pd.DataFrame(dict(id=1, i=range(253), status=9, recovered=False, ret=.001, px=1., adj=1., volume=3))
        windows = pd.DataFrame([dict(id=1, k=252, fill=days[252], clean=True, traded=True, liquid=True, exact=True)])
        bars.loc[252, "status"] = 10
        self.assertEqual(rebuild(bars, windows, days).i.tolist(), [252])
        bars.loc[0, "status"] = 10
        with self.assertRaisesRegex(ValueError, "exact"):
            rebuild(bars, windows, days)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            rebuild(pd.concat([bars, bars]), windows, days)

    def test_missing_bar_breaks_chain_and_fill_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            folder = Path(tmp) / "breadth-v14"
            folder.mkdir()
            db.sql("""select id,i,9 as status,false as recovered, if(i=253,1,.001) as ret,
                 1 as px,1 as adj,2 as volume from range(1,3) t(id), range(254) u(i)
                 where id=1 or i<>10""").write_parquet(str(folder / "bars-0.parquet"))
            db.sql("create table gold as select id,253 as k,'US' as market,14 as vintage from range(1,3) t(id)")
            from unittest.mock import patch
            from quantlab.volume_basis import Basis
            db.sql("""select 1 id, date '2010-01-04' ex_date, 1 as events, 'cash' as kind,
                      1 as amount, false as wrong_unit where false""").write_parquet(str(folder/"actions.parquet"))
            with patch("quantlab.volume_basis.frozen", return_value={i:Basis("2020-12-31",[]) for i in (1,2)}):
                features(db, Path(tmp))
            self.assertEqual(db.sql("select id from eligible").fetchall(), [(1,)])
            self.assertAlmostEqual(db.sql("select momentum_252 from eligible").fetchone()[0], 1.001**252-1)

    def test_reader_exclusions_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            folder = Path(tmp)
            path = folder / "gold.parquet"
            db.sql("""select id,'US' as market,'ETF' as asset_class,'USD' as currency,
                date '2019-01-02' as fill,date '2018-12-31' as signal, false as us_member,
                if(id=1,2,1) as isin_lines,if(id=3,'review','') as cash_flag, id as momentum_63
                from range(1,4) t(id)""").write_parquet(str(path))
            (folder/"manifest.json").write_text(json.dumps({"version":1,"sha256":{"gold.parquet":digest(path)}}))
            args = (folder,"US","ETF","USD","2019-01-01","2019-12-31")
            self.assertEqual(ranked_signals(*args,unique=False).id.tolist(), [2,1])
            self.assertEqual(ranked_signals(*args,unique=True).id.tolist(), [2])
            self.assertEqual(ranked_signals(*args,include_cash_review=True,unique=False).id.tolist(), [3,2,1])
            with self.assertRaises(ValueError):
                ranked_signals(*args[:-1],"2021-01-01")
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"changed"):
                ranked_signals(*args)
