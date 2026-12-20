import unittest

from quantlab.pilot_requests import build


SYMBOLS = "AGG,BIL,BIV,BSV,DBA,DBB,DBC,DBO,EWA,EWC,EWG,EWJ,EWT,EWW,EWY,EWZ,EZA,GDX,GLD,HYG,LQD,MBB,SHY,SLV,TIP,TLT,VNQ"


def fixture():
    return [dict(symbol=symbol, session=day, close_utc=day+"T"+hour+":00:00Z",
                 orders={"monthly": "100.00"}, quote_utc=None)
            for day, hour in (("2025-07-01", "20"), ("2025-01-02", "21"))
            for symbol in reversed(SYMBOLS.split(","))]


class PilotRequestTests(unittest.TestCase):
    def test_fixed_dates_feed_and_inclusive_end_without_positions(self):
        rows = fixture() + [dict(symbol="AGG", session="2025-02-03", close_utc="2025-02-03T21:00:00Z")]
        common = dict(symbols=SYMBOLS, feed="sip", sort="asc", limit=10000)
        self.assertEqual(build(rows), [
            dict(common, asof="2025-01-02", start="2025-01-02T20:59:00Z", end="2025-01-02T20:59:59.999999999Z"),
            dict(common, asof="2025-07-01", start="2025-07-01T19:59:00Z", end="2025-07-01T19:59:59.999999999Z"),
        ])

    def test_reject_missing_duplicate_substitution_and_clock_drift(self):
        rows = fixture()
        for bad in ([], rows[:-1], rows[1:], rows + rows[:1], rows[1:] + [dict(rows[0], symbol="SPY")],
                    rows[1:] + [dict(rows[0], close_utc="2025-07-01T21:00:00Z")]):
            with self.assertRaises(ValueError):
                build(bad)
