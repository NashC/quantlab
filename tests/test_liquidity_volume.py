from decimal import Decimal as D, localcontext
import unittest
from unittest.mock import patch

from quantlab import liquidity_volume as volume


class LiquidityVolumeTests(unittest.TestCase):
    def setUp(self):
        self.days = volume.history_accounts.sessions()
        i = self.days.index("2011-01-03")
        self.days = self.days[i-22:i+22]
        self.enterContext(patch.object(volume.history_accounts, "sessions", return_value=self.days))
        self.panel = {k:[dict(date=d,close="10") for d in self.days] for k in volume.SYMBOLS}
        self.data = dict(histories=[dict(code=k, volume_basis="as_traded", prices=[
            dict(session=d,close_price="10",volume=str(i+1)) for i,d in enumerate(self.days)
        ]) for k in volume.SYMBOLS])
        self.prices = self.data["histories"][0]["prices"]
        self.rows = [dict(date=d,sleeves={k:dict(trade_usd="0") for k in self.panel}) for d in self.days]

    def test_prior_window(self):
        self.prices[22]["volume"] = "0"
        with localcontext(prec=2):
            medians = volume.build(self.data, self.panel)
        agg = [medians[d]["AGG"] for d in self.days]
        self.assertIsNone(agg[19])
        self.assertEqual(agg[20],105)
        self.assertEqual(agg[22],125)
        self.assertEqual(agg[23:43],[None]*20)
        self.assertEqual(agg[43],335)

    def test_tickets_and_missing(self):
        self.prices[22].pop("volume")
        for i, trade in ((21,"200"),(22,"-1.25"),(23,"10"),(24,"1E-31"),(43,"3.35")):
            self.rows[i]["sleeves"]["AGG"]["trade_usd"] = trade
        medians = volume.build(self.data,self.panel)
        agg = volume.evaluate(self.rows,medians)["AGG"]
        self.assertEqual((agg["tickets"],agg["missing"]),(3,1))
        self.assertEqual(D(agg["max_bp"]),100)
        self.assertEqual(agg["max_day"],self.days[22])

    def test_panel_and_calendar(self):
        for change in (dict(close_price="11"),dict(session=self.days[1]),dict(volume="NaN")):
            original = self.prices[0]
            self.prices[0] = dict(original,**change)
            with self.assertRaises(ValueError):
                volume.build(self.data,self.panel)
            self.prices[0] = original
        medians = volume.build(self.data,self.panel)
        self.rows[23]["date"] = self.days[22]
        with self.assertRaises(ValueError):
            volume.evaluate(self.rows,medians)
