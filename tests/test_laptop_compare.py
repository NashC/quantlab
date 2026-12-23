import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from quantlab import laptop_compare as lc
from quantlab.codec import digest, json_bytes


class LaptopComparison(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data=dict(days=lc.engine.explore.sessions_for(date(2024,1,2),date(2024,2,1)),events=[])
        for field in ("prices","adjusted","dollars"):
            self.data[field]={s:[D(100)]*len(self.data["days"]) for s in lc.engine.CODES}
        for field in ("prices","adjusted"):
            self.data[field]["BX"][3:]=[D(110)]*(len(self.data["days"])-3)
            self.data[field]["BX"][-1]=D(121)
        self.enterContext(patch.object(lc,"PANEL",digest(json_bytes(self.data))))
        self.load=self.enterContext(patch.object(lc.engine,"panel",return_value=self.data))
        self.revision=self.enterContext(patch.object(lc,"_provenance",return_value=dict(commit="a"*40,dirty=False)))
        self.settings=dict(top=1,lookback=3,interval=21,minimum=0,fee_bp=0)

    def test_replay_recalculates_from_verified_inputs(self):
        key,p=lc.run(self.folder,self.settings)
        self.assertEqual(p["accounts"]["ranked"]["ending_nav"],D(11000))
        self.assertEqual(p["accounts"]["matched_spy"]["ending_nav"],D(10000))
        self.assertEqual(len(p["accounts"]["matched_equal"]["marks"]),len(self.data["days"])-3)
        self.assertIn(key,lc.render(key,p))
        self.assertNotIn("<script",lc.render(key,p))
        self.assertEqual(lc.run(self.folder,replay=key),(key,p))
        self.assertEqual(lc.run(self.folder,self.settings)[0],key)
        self.load.assert_called_once()
        other=lc.run(self.folder,self.settings|dict(top=2))[0]
        self.assertNotEqual(key,other)
        self.assertFalse(p["research_authorized"])

    def test_panel_extraction_uses_original_precision(self):
        from decimal import getcontext,localcontext
        def source():
            self.assertEqual(getcontext().prec,28)
            return self.data
        self.load.side_effect=source
        with localcontext() as ctx:
            ctx.prec=80
            lc.run(self.folder,self.settings)
            self.assertEqual(ctx.prec,80)

    def test_replay_missing_panel_never_rescans(self):
        key,_=lc.run(self.folder,self.settings)
        (self.folder/(lc.PANEL+".json")).unlink()
        with self.assertRaisesRegex(ValueError,"Restore"):
            lc.run(self.folder,replay=key)
        self.load.assert_called_once()

    def test_bad_ledger_is_not_saved(self):
        result=lc.engine.compare(self.data,**self.settings)
        for field in ("drawdown","fees","ending_cash","net_return"):
            with patch.dict(result["ranked"],{field:D(123)}), patch.object(
                    lc.engine,"compare",return_value=result), self.assertRaisesRegex(ValueError,"ledger"):
                lc.run(self.folder,self.settings)
        self.assertEqual(len(list(self.folder.glob("*.json"))),1)

    def test_modified_panel_or_result_is_blocked(self):
        key,p=lc.run(self.folder,self.settings)
        p["accounts"]["ranked"]["ending_nav"]=D(0)
        changed=lc.store._put(self.folder,p)
        with self.assertRaisesRegex(ValueError,"Replay differs"):
            lc.run(self.folder,replay=changed)
        (self.folder/(lc.PANEL+".json")).write_text("{}")
        with self.assertRaisesRegex(ValueError,"checksum"):
            lc.run(self.folder,replay=key)
        self.load.assert_called_once()

    def test_different_release_and_changed_original(self):
        key,_=lc.run(self.folder,self.settings)
        self.data["prices"]["BX"][0]=D(99)
        with self.assertRaisesRegex(ValueError,"Archive differs"):
            lc.run(self.folder,self.settings,rebuild=True)
        self.revision.return_value=dict(commit="b"*40,dirty=False)
        with self.assertRaisesRegex(ValueError,"recorded revision"):
            lc.run(self.folder,replay=key)
