from decimal import Decimal as D, localcontext
import unittest

from quantlab import downmatch_orders, history_accounts, lag_execution, matched_bills


def fixture(universe):
    days = history_accounts.sessions()
    base = [dict(date=d, total_return=".01" if i else None) for i,d in enumerate(days)]
    panel = {k: [r.copy() for r in base] for k in universe}
    equal = matched_bills.allocate(universe - {"BIL"}, D(".2"))
    orders = {d: equal.copy() for i,d in enumerate(days) if not i or d[:7] != days[i-1][:7]}
    return days, panel, orders


class DownmatchTests(unittest.TestCase):
    def test_window_only_prior_closes_and_bills(self):
        days, panel, orders = fixture(lag_execution.BONDS)
        i = next(j for j,d in enumerate(days) if j > 126 and d in orders)
        day = days[i]
        # A 4% allocation to the only losing fund vs 1/9 at full exposure.
        orders[day] = {k:D(".095") for k in panel}
        orders[day].update(BIL=D(".2"), AGG=D(".04"))
        for j in (i-126, i-1):
            panel["AGG"][j]["total_return"] = ".001"
        for j in (i-127, i):
            panel["AGG"][j]["total_return"] = "-.8"
        with localcontext() as ctx:
            ctx.prec = 6
            matched, stats = downmatch_orders.build(panel, orders)
        self.assertEqual(matched[days[0]], orders[days[0]])
        self.assertEqual(stats[days[0]], dict(state="warmup", target="0", unit="0"))
        self.assertEqual(stats[day]["state"], "matched")
        self.assertAlmostEqual(D(stats[day]["unit"]), D(".001") / D(63).sqrt(), places=28)
        self.assertEqual(matched[day]["BIL"], D(".64"))
        self.assertEqual(sum(matched[day].values()), 1)

    def test_zero_cap_and_exact_boundary(self):
        days, panel, orders = fixture(lag_execution.GLOBAL)
        a, b, c, d = list(orders)[-25::8]
        for day in (b,c):
            for k in panel:
                orders[day][k] = D(0)
            orders[day].update(BIL=D(".2"), GLD=D(".8"))
        for day in (b,c,d):
            j = days.index(day)
            for k in panel.keys() - {"BIL"}:
                for row in panel[k][j-126:j]:
                    row["total_return"] = "0" if day == d or k == "GLD" else ".01"
            if day == b:
                for row in panel["GLD"][j-126:j]:
                    row["total_return"] = "-.01"
                for k in panel.keys() - {"BIL","GLD"}:
                    for row in panel[k][j-126:j]:
                        row["total_return"] = ".02"
        matched, stats = downmatch_orders.build(panel, orders)
        self.assertEqual(stats[a]["state"], "zero")
        self.assertEqual(matched[a]["BIL"], 1)
        self.assertEqual(D(stats[b]["unit"]), 0)
        self.assertGreater(D(stats[c]["unit"]), 0)
        self.assertEqual([stats[day]["state"] for day in (b,c,d)], ["capped","capped","matched"])
        for day in (b,c,d):
            self.assertEqual(matched[day], orders[d])

    def test_invalid_inputs(self):
        _, panel, orders = fixture(lag_execution.BONDS)
        panel["BIL"][-1]["total_return"] = "-1"
        with self.assertRaises(ValueError):
            downmatch_orders.build(panel, orders)
        panel["BIL"].pop()
        with self.assertRaises(ValueError):
            downmatch_orders.build(panel, orders)
