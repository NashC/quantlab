"""Map public lists to the unresolved queue. Ticker matches are discovery leads only."""
import csv
from html.parser import HTMLParser
from pathlib import Path
import re
import sys

from quantlab.gold_issuer_acquire import retrieve


LISTS = {"US": "https://www.ishares.com/us/products/etf-investments",
         "TO": "https://www.blackrock.com/ca/investors/en/products/product-list"}


class Directory(HTMLParser):
    def __init__(self, market):
        super().__init__()
        self.market = market
        self.links = {}
        self.url = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            link = dict(attrs).get("href", "")
            root = LISTS[self.market].rsplit("/", 1)[0]
            path = root[root.index("/", 8):]
            self.url = root + link[len(path):] if re.fullmatch(
                path + r"/[0-9]+/[a-zA-Z0-9%._-]+", link or "") else None

    def handle_data(self, value):
        if self.url and re.fullmatch("[A-Z0-9.]+", value.strip()):
            self.links.setdefault(value.strip(), set()).add(self.url)

    def handle_endtag(self, tag):
        if tag == "a":
            self.url = None


def discover(cache, queue, dest, fetch=False):
    cache.mkdir(mode=0o700, exist_ok=True)
    with queue.open() as f:
        rows = list(csv.DictReader(f))
    with dest.open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow("market code isin currency entry_closes source directory_sha256".split())
        for market, url in LISTS.items():
            data, receipt = retrieve(cache, market+"-list", fetch, url)
            parser = Directory(market)
            parser.feed(data.decode("utf-8-sig"))
            if not parser.links:
                raise ValueError("No product links")
            count = 0
            for r in rows:
                links = parser.links.get(r["code"], set())
                if r["market"] == market and len(links) == 1:
                    writer.writerow([market, r["code"], r["isin"], r["currency"],
                                     r["entry_closes"], next(iter(links)), receipt["sha256"]])
                    count += 1
            print(market, len(parser.links), count)


if __name__ == "__main__":
    discover(*map(Path, sys.argv[1:4]), fetch="--fetch" in sys.argv[4:])
