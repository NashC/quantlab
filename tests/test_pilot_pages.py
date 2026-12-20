import unittest

from quantlab.pilot_pages import MAX_PAGES, parse

QUERY = dict(symbols="AGG,BIL,GLD", start="2025-01-02T20:59:00Z",
             end="2025-01-02T20:59:59.999999999Z", feed="sip", sort="asc",
             asof="2025-01-02", limit=10000)


def page(current=None, following=None, **quotes):
    request = dict(QUERY) if current is None else dict(QUERY, page_token=current)
    return dict(request=request, response=dict(quotes=quotes, next_page_token=following))


class PilotPageTests(unittest.TestCase):
    def test_short_pages_and_missing_symbol(self):
        pages = [page(None, "a=", AGG=[{"t": 1}]), page("a=", "b+"),
                 page("b+", AGG=[{"t": 2}], GLD=[{"t": 3}])]
        self.assertEqual(parse(QUERY, pages), {"AGG": [{"t": 1}, {"t": 2}], "BIL": [], "GLD": [{"t": 3}]})
        self.assertEqual(parse(QUERY, [page()]), dict.fromkeys(("AGG", "BIL", "GLD"), []))

    def test_incomplete_repeated_or_misordered_tokens(self):
        first = page(None, "a")
        missing = page()
        del missing["response"]["next_page_token"]
        for chain in ([], [first], [page("a")], [page(), page()], [first, page("b")],
                      [first, page("a", "b"), page("b", "a"), page("a")],
                      [missing], [page(None, " ")], [page(None, 1)], [page()] * (MAX_PAGES + 1)):
            with self.assertRaises(ValueError):
                parse(QUERY, chain)

    def test_exact_request_and_total_page_limit(self):
        for change in (dict(feed="iex"), dict(symbols="BIL"), dict(limit=10000.0),
                       dict(end="2025-01-02T21:00:00Z"), dict(extra="x")):
            with self.assertRaises(ValueError):
                parse(QUERY, [dict(page(), request={**QUERY, **change})])
        for bad in (page(AGG=[{}]*10000, BIL=[{}]), page(SPY=[]), page(AGG={}),
                    page(AGG=[None]), page(AGG=[{"headers":{}}]), dict(page(), response={"error": "unavailable"})):
            with self.assertRaises(ValueError):
                parse(QUERY, [bad])
