"""Synthetic Treasury XML fixtures. No live services in the test suite."""

import unittest
from unittest.mock import patch

from quantlab import treasury


def entry(day="2004-02-02", bills=False, extra=""):
    if bills:
        fields = {"INDEX_DATE": f"{day}T00:00:00"}
        for week in (4, 13, 26):
            fields[f"ROUND_B1_CLOSE_{week}WK_2"] = "-0.01"
            fields[f"ROUND_B1_YIELD_{week}WK_2"] = "0.00"
    else:
        fields = {"NEW_DATE": f"{day}T00:00:00", "BC_30YEARDISPLAY": "0.00"}
        for tenor in ("3MONTH", "6MONTH", "1YEAR", "2YEAR", "3YEAR", "5YEAR", "7YEAR", "10YEAR"):
            fields[f"BC_{tenor}"] = "3.72"
    quotes = "".join(f"<d:{key}>{value}</d:{key}>" for key, value in fields.items())
    return f"<entry><content><m:properties>{quotes}{extra}</m:properties></content></entry>"


def feed(*entries, bills=False):
    name = "Bill" if bills else "YieldCurve"
    return (
        '<feed xmlns="http://www.w3.org/2005/Atom" '
        'xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" '
        'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">'
        f"<title>DailyTreasury{name}RateData</title>{''.join(entries)}</feed>"
    ).encode()


class TreasuryTests(unittest.TestCase):
    def test_sorted_percentage_points_and_no_display_or_forward_fill(self):
        data = feed(entry("2004-02-04"), entry(extra="<d:BC_1MONTH>0.00</d:BC_1MONTH>"))
        first, last = treasury.parse("curve", data)
        self.assertEqual([first["date"], last["date"]], ["2004-02-02", "2004-02-04"])
        self.assertEqual(first["par_10y_pct"], 3.72)
        self.assertEqual(first["par_1m_pct"], 0)
        self.assertIsNone(last["par_1m_pct"])
        self.assertIsNone(first["par_30y_pct"])

    def test_preserves_bill_conventions_and_negative_quotes(self):
        data = feed(entry(bills=True, extra="<d:CS_4WK_CLOSE_AVG>1.00</d:CS_4WK_CLOSE_AVG>"), bills=True)
        row, = treasury.parse("bills", data)
        self.assertEqual(row["discount_4w_pct"], -0.01)
        self.assertEqual(row["coupon_4w_pct"], 0)
        self.assertIsNone(row["coupon_8w_pct"])
        with self.assertRaises(ValueError):
            treasury.parse("curve", data)
        with self.assertRaises(ValueError):
            treasury.parse("bills", feed(entry(bills=True, extra="<d:ROUND_B1_CLOSE_8WK_2>1</d:ROUND_B1_CLOSE_8WK_2>"), bills=True))

    def test_optional_null_is_missing_and_continuation_is_never_silent(self):
        blank = '<d:BC_1MONTH m:null="true" />'
        raw = feed(entry(extra=blank))
        self.assertIsNone(treasury.parse("curve", raw)[0]["par_1m_pct"])
        for invalid in (raw.replace(b"true", b"false"), raw.replace(b"true", b"invalid"),
                        raw.replace(b"</feed>", b'<link rel="next" href="next"/></feed>'),
                        raw.replace(b"</feed>", b"<title>duplicate</title></feed>")):
            with self.assertRaises(ValueError):
                treasury.parse("curve", invalid)

    def test_early_52_week_pair_is_quarantined_without_affecting_other_tenors(self):
        pair = ("<d:ROUND_B1_CLOSE_52WK_2>2.1</d:ROUND_B1_CLOSE_52WK_2>"
                "<d:ROUND_B1_YIELD_52WK_2>2.2</d:ROUND_B1_YIELD_52WK_2>")
        raw = feed(entry("2002-01-30", True, pair), bills=True)
        rows = treasury.parse("bills", raw)
        quality = treasury.quality(rows)
        self.assertIsNone(rows[0]["discount_52w_pct"])
        self.assertIsNone(rows[0]["coupon_52w_pct"])
        self.assertEqual(quality["quoted_rows"]["coupon_52w_pct"], 0)
        self.assertEqual(quality["quoted_rows"]["coupon_4w_pct"], 1)
        self.assertEqual(quality["quarantined_52w_dates"], ["2002-01-30"])
        self.assertEqual(treasury.parse("bills", raw, legacy=True)[0]["coupon_52w_pct"], 2.2)
        later = feed(entry("2008-06-03", True, pair), bills=True)
        self.assertEqual(treasury.parse("bills", later)[0]["coupon_52w_pct"], 2.2)

    def test_rejects_bad_dates_and_mixed_years(self):
        for day in ("2004-02-02", "2004-02-31", "2004-02-07", "2004-2-03", "2005-01-04", "1989-01-03"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                treasury.parse("curve", feed(entry(), entry(day)))

    def test_rejects_unparseable_rates_and_wrong_schema(self):
        raw = feed(entry())
        for data in (b"", b"<html/>", feed(), raw[:-8], b"<!DOCTYPE feed>" + raw,
                     b" " * (2 * 1024 * 1024) + raw, raw.replace(b"d:BC_10YEAR", b"d:OTHER"),
                     raw.replace(b"BC_3MONTH", b"BC_3YEAR"), raw.replace(b"BC_30YEARDISPLAY", b"BC_99YEAR"),
                     raw.replace(b"<d:BC_1YEAR>", b'<d:BC_1YEAR m:null="true">'),
                     *(raw.replace(b"3.72", rate) for rate in (b"", b"3%", b"NaN", b"1e1", b"372", b"-99"))):
            with self.subTest(data=data[-100:]), self.assertRaises(ValueError):
                treasury.parse("curve", data)

    @patch("quantlab.treasury.build_opener")
    def test_fetch_one_year_and_reject_wrong_year_and_response(self, opener):
        response = opener.return_value.open.return_value.__enter__.return_value
        response.status = 200
        response.headers.get_content_type.return_value = "application/xml"
        response.read.return_value = feed(entry())
        source, raw = treasury.fetch("curve", 2004)
        self.assertEqual(source, "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                         "pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value=2004")
        self.assertEqual(source, opener.return_value.open.call_args.args[0].full_url)
        self.assertEqual(raw, feed(entry()))
        response.read.assert_called_once_with(2 * 1024 * 1024 + 1)
        with self.assertRaises(ValueError):
            treasury.fetch("curve", 2005)
        response.status = 206
        with self.assertRaises(ValueError):
            treasury.fetch("curve", 2004)
        response.status = 200
        response.headers.get_content_type.return_value = "text/html"
        with self.assertRaises(ValueError):
            treasury.fetch("curve", 2004)
        opener.return_value.open.side_effect = TimeoutError
        with self.assertRaisesRegex(ValueError, "request failed"):
            treasury.fetch("curve", 2004)

    @patch("quantlab.treasury.build_opener")
    def test_invalid_request_never_connects(self, opener):
        for series, year in (("curve", 1989), ("bills", 2001), ("bills", "2020"), ("curve", 9999), ("other", 2010)):
            with self.assertRaises(ValueError):
                treasury.fetch(series, year)
        opener.assert_not_called()
        with self.assertRaisesRegex(ValueError, "redirect"):
            treasury._NoRedirect().redirect_request(None, None, 302, None, None, "http://example.invalid")
