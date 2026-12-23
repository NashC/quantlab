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

    def test_refuse_modified_scope_before_loading(self):
        for change in (dict(top=True),dict(fee_bp=101),dict(interval=0),dict(path="/tmp")):
            with self.assertRaises(ValueError):
                self.call(action="run",settings=self.settings|change)
        self.app.source={"bundle":"other"}
        with self.assertRaises(ValueError):
            self.call(action="run",settings=self.settings)
        self.panel.assert_not_called()
