from pathlib import Path
import sys
import tempfile
import unittest

from quantlab import explore_liquidity as study, liquidity_report, liquidity_quotes, liquidity_volume


def fixture():
    policy = dict(volume_sessions=20, order_cost_bp=5, start=2011,end=2025,
                  fees_sha256="a"*64, quotes_sha256=None, research_authorized=False,
                  prospective_approved=False, retrospective=True)
    row = dict(tickets=1,missing=0,max_bp=".05",max_day="2011-01-03")
    item = dict(tickets=10,traded="900",volume=dict.fromkeys(liquidity_volume.SYMBOLS,row))
    result = dict(activity=dict.fromkeys(liquidity_report.LABELS,item),
                  crossings={n:[["1.01","1.02"]] for n in liquidity_report.LABELS if n!="selective"})
    return dict(plan_sha256="c"*64,research_authorized=False,
                result=dict(policy=policy,groups=dict(bonds=result),quotes={}))


class LiquidityReportTests(unittest.TestCase):
    def test_coverage(self):
        packet = fixture()
        self.assertIn("No quotes or fills supplied",liquidity_report.render(packet))
        packet["result"]["groups"]["bonds"]["activity"]["agg"]["tickets"] = 11
        with self.assertRaisesRegex(ValueError,"coverage"):
            liquidity_report.render(packet)

    def test_private_sample_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder / "quotes.csv"
            path.write_text(liquidity_quotes.HEADER+"\nAGG,2023-01-03T16:00:00Z,99,101,,,,,\n")
            path.chmod(0o600)
            key = study._pin_quotes(folder,path)
            path.unlink()
            packet = fixture()
            packet["result"]["policy"]["quotes_sha256"] = key
            packet["result"]["quotes"] = study._quotes(folder,key)
            self.assertIn("Private sample supplied",liquidity_report.render(packet))
            (folder/(key+".json")).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"checksum"):
                study._quotes(folder,key)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(liquidity_report.render(fixture()))
