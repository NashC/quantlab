"""Independent downside matching examples using index levels alone."""

import unittest
from decimal import Decimal as D, localcontext

from quantlab import history_accounts, lag_execution, downmatch_audit


def fixture(universe, weight, gain=False):
    days = history_accounts.sessions()
    fills = [i for i, d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
    end = fills[-1]
    names = sorted(universe - {"BIL"})
    flat = [dict(date=d, total_index="100") for d in days]
    panel = dict.fromkeys(universe, flat)
    for name in names:
        panel[name] = flat.copy()
        # BIL gains 1%, all funds except the first match bills or outperform.
        # The first loses 8%, so its excess return is -9%.
        value = "92" if name == names[0] else ("103" if gain else "101")
        panel[name][end-1] = dict(flat[end-1], total_index=value)
        panel[name][end] = dict(flat[end], total_index="1")
    panel["BIL"] = flat.copy()
    panel["BIL"][end-1] = dict(flat[end-1], total_index="101")
    order = dict.fromkeys(names, D(0))
    order.update(BIL=D(".2"))
    order[names[0]], order[names[1]] = weight, D(".8") - weight
    orders = {days[i]: order for i in fills}
    stats, matched = {}, {}
    for i in fills:
        warm = i <= 126
        stats[days[i]] = dict(state="warmup" if warm else "zero", target="0", unit="0")
        matched[days[i]] = split(names, D(".8") if warm else D(0))
    return panel, orders, matched, stats


def split(names, exposure):
    units, extra = divmod(int(exposure * 10**24), len(names))
    row = {k: D(units + (i < extra)).scaleb(-24) for i, k in enumerate(names)}
    return dict(row, BIL=1-exposure)


class DownmatchAuditTests(unittest.TestCase):
    def test_exact_match_and_prior_close(self):
        panel, orders, matched, stats = fixture(lag_execution.BONDS, D(".05"))
        day = max(stats)
        with localcontext(prec=60):
            stats[day] = dict(state="matched", target=str(D(".0045") / D(126).sqrt()),
                              unit=str(D(".01") / D(126).sqrt()))
        names = sorted(panel.keys() - {"BIL"})
        matched[day] = split(names, D(".45"))
        downmatch_audit.verify(panel, orders, matched, stats)
        matched[day][names[0]] += D("1e-24")
        matched[day][names[1]] -= D("1e-24")
        with self.assertRaisesRegex(ValueError, "equal split"):
            downmatch_audit.verify(panel, orders, matched, stats)

    def test_zero_unit_positive_target_caps_and_bad_evidence(self):
        panel, orders, matched, stats = fixture(lag_execution.GLOBAL, D(".8"), gain=True)
        day = max(stats)
        with localcontext(prec=60):
            stats[day] = dict(state="capped", target=str(D(".072") / D(126).sqrt()), unit="0")
        matched[day] = split(sorted(panel.keys() - {"BIL"}), D(".8"))
        downmatch_audit.verify(panel, orders, matched, stats)
        stats[day]["target"] = "NaN"
        with self.assertRaisesRegex(ValueError, "risk"):
            downmatch_audit.verify(panel, orders, matched, stats)
        del orders[day]
        with self.assertRaisesRegex(ValueError, "calendar"):
            downmatch_audit.verify(panel, orders, matched, stats)

    def test_full_panel_distinct_return_sources(self):
        from quantlab import semideviation_orders, downmatch_orders

        panel = {}
        with localcontext(prec=65):
            for n, name in enumerate(sorted(lag_execution.BONDS)):
                previous = None
                rows = panel[name] = []
                for i, day in enumerate(history_accounts.sessions()):
                    level = D(1000 + (i * (n + 1) % 37))
                    change = format(level / previous - 1, "f") if previous else None
                    rows.append(dict(date=day, total_index=str(level), total_return=change))
                    previous = level
        orders = semideviation_orders.build(panel)
        matched, stats = downmatch_orders.build(panel, orders)
        downmatch_audit.verify(panel, orders, matched, stats)
        panel["BIL"][110]["total_index"] = "1100"
        with self.assertRaises(ValueError):
            downmatch_audit.verify(panel, orders, matched, stats)
