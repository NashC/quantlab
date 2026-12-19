from pathlib import Path
import sys
import unittest

from quantlab import explore_bands as study, band_report, friction_gaps, history_accounts


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return=".4")
    case = dict(cost_usd="300",mean_bil=".25",ledger_sha256="d"*64,
                periods=dict.fromkeys([friction_gaps.FULL,*friction_gaps.WINDOWS],row))
    controls = dict.fromkeys(("mix","fixed"),dict.fromkeys(friction_gaps.CASES,case))
    days = history_accounts.sessions()
    fills = [d for i,d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
    fees = list(map(str,study.FEES))
    cases = {str(b):dict(fills=fills.copy(),accounts=dict.fromkeys(fees,case)) for b in study.BANDS}
    extreme = dict(month="2011-01",gap="0")
    attr = dict(total="0", first="0", second="0", third="0", best=extreme, worst=extreme)
    screens = {k:dict(state="BLOCKED", blockers={"US:RSP":["<invalid>"]}, warnings={})
               for k in ("styles","bonds")}
    policy = dict(bands=list(study.BANDS),fees=list(study.FEES),trigger="prior_close_half_l1_gte_percent",
                  strategy="mix",start=2011,end=2025, screens=screens, groups=["original"],
                  friction_sha256="a"*64, research_authorized=False, prospective_approved=False, retrospective=True)
    result = dict(controls=controls, cases=cases, attribution=dict.fromkeys(fees,attr))
    return dict(plan_sha256="c"*64, research_authorized=False, result=dict(policy=policy,groups={"original":result}))


class BandReportTests(unittest.TestCase):
    def test_boundary(self):
        from quantlab import band_audit
        panel = dict.fromkeys(("a","b"), [dict(total_index="1")])
        orders = {"first":{"a":".3","b":".7"},"next":{"a":".5","b":".5"}}
        self.assertTrue(band_audit.boundary(panel,orders,["first","next"],0,1,20))
        orders["next"] = {"a":".49999999999999999999","b":".50000000000000000001"}
        self.assertFalse(band_audit.boundary(panel,orders,["first","next"],0,1,20))

    def test_invalid_exposure(self):
        packet = fixture()
        packet["result"]["groups"]["original"]["cases"]["5"]["accounts"]["5"]["mean_bil"] = "2"
        with self.assertRaisesRegex(ValueError, "exposure"):
            band_report.render(packet)

    def test_missing_fill(self):
        packet = fixture()
        self.assertIn("&lt;invalid&gt;", band_report.render(packet))
        packet["result"]["groups"]["original"]["cases"]["0"]["fills"].pop()
        with self.assertRaisesRegex(ValueError, "resets"):
            band_report.render(packet)

    def test_timing(self):
        packet = fixture()
        packet["result"]["groups"]["original"]["attribution"]["5"]["first"] = ".01"
        with self.assertRaisesRegex(ValueError, "attribution"):
            band_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(band_report.render(fixture()))
