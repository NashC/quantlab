"""Import the SPY December 2022 NPORT-EX schedule as a retrospective proxy.

The schedule identifies positions by name, including distinct share classes.
It has no stable security IDs or index membership assertions. Never substitute
the separate NPORT-P table. For example, FMC has 1,385,103 shares here versus
1,393,128 there. The difference remains unresolved.
"""

from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import json
import re


_BASE = "https://www.sec.gov/Archives/edgar/data/884394/000175272423046862/"
SOURCE = _BASE + "NPORT_J905_27092374_1222.htm"
FILING = _BASE + "0001752724-23-046862-index.htm"
REPORT_DATE = "2022-12-31"
FILED = "2023-02-28"
# Conservative next session after SEC acceptance, never the report date.
AVAILABLE = "2023-03-01"
# Derived independently from the rendered exhibit, including footnote markers.
_DIGEST = "78d97dca22bad432e44052ef576a0db245af5fb5a68a0d5b5d7b8a98013aca22"
_AMOUNT = re.compile(r"\$?([1-9]\d{0,2}(?:,\d{3})*|[1-9]\d*)")


class _Schedule(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cells = None
        self.parts = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells = []
        elif tag in ("td", "th") and self.cells is not None:
            self.parts = []

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.parts is not None:
            cell = " ".join("".join(self.parts).split())
            if cell and cell != "$":
                self.cells.append(cell)
            self.parts = None
        elif tag == "tr" and self.cells is not None:
            if len(self.cells) == 3:
                name, shares, value = self.cells
                units, usd = _AMOUNT.fullmatch(shares), _AMOUNT.fullmatch(value)
                if units and usd:
                    self.rows.append((name, int(units[1].replace(",", "")),
                                      int(usd[1].replace(",", ""))))
            self.cells = self.parts = None


def import_spy_exhibit(html: str, *, as_of: str) -> dict:
    """Read local exhibit HTML. The caller must supply the original SEC exhibit."""
    if (type(as_of) is not str or date.fromisoformat(as_of).isoformat() != as_of
            or as_of < AVAILABLE):
        raise ValueError("SPY proxy unavailable before " + AVAILABLE)
    if not isinstance(html, str) or not html:
        raise ValueError("Expected SEC exhibit HTML")
    parser = _Schedule()
    parser.feed(html)
    parser.close()
    rows = sorted((re.sub(r"\s+", "", name), shares, value)
                  for name, shares, value in parser.rows)
    digest = sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
    if digest != _DIGEST:
        raise ValueError("Incomplete or different SPY December 2022 common stock schedule")
    return dict(source_html_sha256=sha256(html.encode("utf-8")).hexdigest(),
                as_of=as_of, source=SOURCE, filing=FILING, report_date=REPORT_DATE,
                filed=FILED, available=AVAILABLE, schedule_sha256=digest,
                holdings=[dict(name=name, shares=s, usd=v) for name, s, v in parser.rows],
                coverage=dict(positions=len(rows), shares=sum(s for _, s, _ in rows),
                              value_usd=sum(v for _, _, v in rows)),
                membership_verified=False,
                gaps=dict(index_roster="unknown", unresolved_security_ids=len(rows),
                          nport_p_reconciliation="unresolved", subsequent_changes="unknown"))
