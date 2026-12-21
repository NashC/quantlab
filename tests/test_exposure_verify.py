import unittest
from decimal import Decimal as D
from unittest.mock import patch

from quantlab import exposure_verify, strategy_account, strategy_walk
from test_strategy_walk import fixture


class ExposureVerifyTests(unittest.TestCase):
    def test_delayed_order_and_interval_exposure(self):
        days = strategy_walk.sessions()
        panel = fixture(days)
        # Leave only the warm-up spike. All post-entry marks are constant,
        # making the exact matched target a simple fraction of held sessions.
        for row in panel["SPY"]:
            if row["date"] >= "2017-02-01":
                row.update(close="100", total_index="1", total_return="0")
        dates = [d for i, d in enumerate(days) if d >= "2017" and days[i-1][:7] != d[:7]]
        targets = dict.fromkeys(dates, D(0))
        targets[dates[0]] = D(".8")
        fills = [dates[0]] + [days[days.index(d)+5] for d in dates[1:]]
        intervals = len(days) - days.index(fills[0]) - 1
        held = days.index(fills[1]) - days.index(fills[0])
        match = D(".8") * held / intervals
        orders = dict(strategy=dict(zip(fills, targets.values())), monthly=dict.fromkeys(fills, D(".8")),
                      matched=dict.fromkeys(fills, match))
        accounts = {name: strategy_account.ledger(panel, weights, fee_bp="15")
                    for name, weights in orders.items()}

        def check():
            exposure_verify.verify(panel, "SPY", targets, "15", 5, orders, accounts)

        check()
        for mapping, key, value in (
            (targets, dates[1], D(".8")),
            (orders, "strategy", targets),
            (orders["matched"], fills[1], D(".5")),
            (orders["monthly"], fills[0], D(".7")),
            (accounts["strategy"][held], "cost_usd", "0"),
            (accounts["matched"][1], "net_return", "0.5"),
            (accounts["monthly"][1]["sleeves"]["SPY"], "weight", "0"),
        ):
            with self.subTest(key=key), patch.dict(mapping, {key:value}):
                with self.assertRaises(ValueError):
                    check()
        # Consistent ledger, wrong exposure due to including the terminal mark.
        orders["matched"] = dict.fromkeys(fills, D(".8") * held / (intervals+1))
        accounts["matched"] = strategy_account.ledger(panel, orders["matched"], fee_bp="15")
        with self.assertRaisesRegex(ValueError, "exposure mismatch"):
            check()
