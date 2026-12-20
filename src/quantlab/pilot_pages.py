"""P46.2 Validate an offline chain of recorded SIP quote pages."""

from quantlab.historian import require
from quantlab.quote_coverage import SYMBOLS

MAX_PAGES = 100
_FIELDS = {"symbols", "start", "end", "feed", "sort", "asof", "limit"}


def parse(query, pages):
    """Bind captured pages to the planned query and retain events in receipt order.

    A terminal null token establishes pagination completion even for an empty
    result. A missing ticker stays empty. Event eligibility is checked separately.
    """
    require(isinstance(query, dict) and query.keys() == _FIELDS
            and type(query["limit"]) is int and query["limit"] == 10000
            and all(isinstance(query[k], str) and query[k] for k in _FIELDS - {"limit"})
            and query["feed"] == "sip" and query["sort"] == "asc", "Invalid pilot query")
    symbols = query["symbols"].split(",")
    require(symbols == sorted(set(symbols)) and set(symbols) <= SYMBOLS, "Unexpected pilot symbols")
    require(isinstance(pages, list) and 0 < len(pages) <= MAX_PAGES, "Missing or excessive pilot pages")
    result = {symbol: [] for symbol in symbols}
    seen = set()
    expected = query
    for i, page in enumerate(pages):
        require(isinstance(page, dict) and page.keys() == {"request", "response"}
                and page["request"] == expected and type(page["request"]["limit"]) is int,
                "Pilot request differs from expected page")
        response = page["response"]
        require(isinstance(response, dict) and response.keys() == {"quotes", "next_page_token"}
                and isinstance(response["quotes"], dict) and response["quotes"].keys() <= result.keys(),
                "Unexpected pilot quote response")
        count = 0
        for symbol, rows in response["quotes"].items():
            require(isinstance(rows, list) and len(rows) <= query["limit"] - count
                    and all(isinstance(row, dict) and row.keys() <=
                            {"t", "ap", "bp", "as", "bs", "ax", "bx", "c", "z"} for row in rows), "Invalid pilot quote rows")
            count += len(rows)
            result[symbol].extend(rows)
        token = response["next_page_token"]
        if token is None:
            require(i == len(pages) - 1, "Unexpected page after final pilot response")
        else:
            require(isinstance(token, str) and 0 < len(token) <= 4096 and token.isprintable()
                    and token == token.strip() and token not in seen, "Invalid or repeated pilot page token")
            require(i < len(pages) - 1, "Incomplete pilot pagination")
            seen.add(token)
            expected = dict(query, page_token=token)
    return result
