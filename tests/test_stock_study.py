from datetime import date
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import explore_studio, stock_multiyear as m


class BrowserStudyTests(unittest.TestCase):
    def setUp(self):
        self.app=explore_studio.Studio(Path(self.enterContext(tempfile.TemporaryDirectory()))/"runs")
        self.app.startup_provenance={"dirty":False}
        self.enterContext(patch("quantlab.lineage._provenance",return_value={"dirty":False}))
        self.settings=dict(top=2,interval=5,lookback=4,minimum=0,fee_bp=5)
        days=m.explore.sessions_for(date(2024,1,2),date(2024,3,1))
        self.data=dict(days=days,events=[])
        for key in ("prices","adjusted","dollars"):
            self.data[key]={s:[Decimal(100)]*len(days) for s in m.CODES}
        self.panel=self.enterContext(patch.object(m,"panel",return_value=self.data))

    def call(self,**request):
        return self.app.call("/api/stock-study",request)

    def test_save_and_replay(self):
        r=self.call(action="run",settings=self.settings)
        self.assertFalse(r["research_authorized"])
        self.assertEqual(set(r["accounts"]),{"matched_equal","matched_spy","ranked"})
        self.assertNotIn("inputs",r)
        self.assertEqual(set(r["pending"].values()),{Decimal(0)})
        self.assertEqual(self.call(action="replay",receipt=r["receipt"]),r)
        self.data["dollars"]["FICO"][0]=Decimal(99)
        with self.assertRaisesRegex(ValueError,"Different inputs"):
            self.call(action="replay",receipt=r["receipt"])

    def test_sample_is_pinned_read_only_and_uses_only_trailing_volume(self):
        from quantlab import stock_sample_preview as sample, explore_studies
        members = [f"S{i}" for i in range(100)]
        days = sample.stock_archive_screen.sessions()
        data = dict(days=days, members=members, lineage=sample.pilot_projection.LINEAGE,
                    counts=dict(selected_delisted=5), research_authorized=False,
                    dollars={s:["100"]*len(days) for s in members})
        # Session zero and the final session cannot affect the decisions.
        data["dollars"]["S0"][0]="1"
        data["dollars"]["S1"][-1]="1"
        data["dollars"]["S2"][4]="99.99"
        folder=self.app.root/"stock-sample"
        folder.mkdir(mode=0o700)
        key=explore_studies._put(folder,data)
        with patch.object(sample,"PACKET",key):
            settings=self.settings|dict(minimum=100)
            result=self.call(action="preview",settings=settings)
            self.assertEqual((result["fewest"],result["most"]),(99,100))
            self.assertEqual(result["last_pass"],sorted(members))
            self.assertEqual(result["decisions"],len(range(4,501,5)))
            self.assertFalse(result["research_authorized"])
            self.assertNotIn("accounts",result)
            empty=self.call(action="preview",settings=settings|dict(minimum=101))
            self.assertEqual(empty["decisions"],empty["shortfalls"])
            self.assertEqual(empty["shortfall_dates"],days[4:501:5])
            (folder/(key+".json")).write_text("{}")
            with self.assertRaisesRegex(ValueError,"checksum"):
                self.call(action="preview",settings=settings)
        self.panel.assert_not_called()

    def test_custom_receipt_and_invalid_scope(self):
        days=self.data["days"]
        scope=dict(symbols=["BX","UBER"],start=days[2],end=days[-2])
        for bad in (None,dict(scope,symbols=["SPY","UBER"]),dict(scope,symbols=["BX"]*2),
                    dict(scope,end=days[5]),dict(scope,start="2024-01-07"),dict(scope,extra=True)):
            with self.assertRaises(ValueError):
                self.call(action="run",settings=self.settings|dict(scope=bad))
        self.panel.assert_not_called()
        r=self.call(action="run",settings=self.settings|dict(scope=scope))
        self.assertEqual(self.call(action="replay",receipt=r["receipt"]),r)
        self.assertEqual(r["settings"]["scope"],scope)

    def test_refuse_modified_scope_before_loading(self):
        for change in (dict(top=True),dict(fee_bp=101),dict(interval=0),dict(path="/tmp")):
            with self.assertRaises(ValueError):
                self.call(action="run",settings=self.settings|change)
        self.app.source={"bundle":"other"}
        with self.assertRaises(ValueError):
            self.call(action="run",settings=self.settings)
        self.panel.assert_not_called()
