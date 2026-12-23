"""Opt-in, additive evidence for geared ETFs. Existing receipt logic is unchanged.

ProShares Trust's geared prospectus, cover listing and individual fund
investment objectives. The June 12 supplement is used as the observation
date, without backdating it to the October 2017 original. EDGAR recorded
the document after the close on June 12, 2018 at 17:09:31.
https://www.sec.gov/Archives/edgar/data/1174610/000119312518190659/
https://www.sec.gov/Archives/edgar/data/1174610/000119312518190659/d590354d497.htm

This carries the last disclosed mandate forward for exploratory screening.
It cannot establish continuous historical identity or unchanged objectives.
"""
from datetime import date

from quantlab import etf_dated


_SOURCE = "https://www.sec.gov/Archives/edgar/data/1174610/000119312518190659/d590354d497.htm"
_OBSERVED = "2018-06-12"
# Explicit symbols grouped by the disclosed index and daily target. Matrix
# names guard against ticker reuse and never independently assign a mandate.
_PREFIX = {-1: "Short", -2: "UltraShort", -3: "UltraPro Short", 2: "Ultra", 3: "UltraPro"}
_ROWS = (
    ("S&P500", "Equity", {-1:"SH", -2:"SDS", -3:"SPXU", 2:"SSO", 3:"UPRO"}),
    ("QQQ", "Equity", {-1:"PSQ", -2:"QID", 2:"QLD", 3:"TQQQ"}),
    ("Dow30", "Equity", {-1:"DOG", -2:"DXD", -3:"SDOW", 2:"DDM", 3:"UDOW"}),
    ("MidCap400", "Equity", {-1:"MYY", -3:"SMDD", 2:"MVV", 3:"UMDD"}),
    ("Russell2000", "Equity", {-1:"RWM", -2:"TWM", -3:"SRTY", 2:"UWM", 3:"URTY"}),
    ("SmallCap600", "Equity", {-2:"SDD", 2:"SAA"}),
    ("Financials", "Equity", {-1:"SEF", -2:"SKF", 2:"UYG"}),
    ("Real Estate", "Real estate", {-1:"REK", -2:"SRS", 2:"URE"}),
    ("Nasdaq Biotechnology", "Equity", {-2:"BIS", 2:"BIB"}),
    ("Oil & Gas", "Equity", {-2:"DUG"}),
    ("Technology", "Equity", {-2:"REW", 2:"ROM"}),
    ("MSCI EAFE", "Equity", {-1:"EFZ", 2:"EFO"}),
    ("MSCI Emerging Markets", "Equity", {-1:"EUM", -2:"EEV", 2:"EET"}),
    ("FTSE China 50", "Equity", {-1:"YXI", -2:"FXP", 2:"XPP"}),
    ("FTSE Europe", "Equity", {-2:"EPV"}),
    ("MSCI Brazil Capped", "Equity", {-2:"BZQ", 2:"UBR"}),
    ("MSCI Japan", "Equity", {-2:"EWV"}),
    ("Basic Materials", "Equity", {2:"UYM"}),
    ("Consumer Goods", "Equity", {2:"UGE"}),
    ("Consumer Services", "Equity", {2:"UCC"}),
    ("Industrials", "Equity", {2:"UXI"}),
    ("Semiconductors", "Equity", {2:"USD"}),
    ("Utilities", "Equity", {2:"UPW"}),
    ("7-10 Year Treasury", "Fixed income", {-1:"TBX", -2:"PST", 2:"UST"}),
    ("20+ Year Treasury", "Fixed income", {-1:"TBF", -2:"TBT", -3:"TTT", 2:"UBT"}),
    ("High Yield", "Fixed income", {-1:"SJB"}),
)
_RECORDS = {code:(f"ProShares {_PREFIX[target]} {index}", asset, target)
            for index, asset, funds in _ROWS for target, code in funds.items()}


def classify(item, signal_date):
    """Preserve all existing classifications. Use new evidence only for new symbols."""
    previous = etf_dated.classify(item, signal_date)
    record = _RECORDS.get(item.get("code"))
    if previous["reviewed"] or record is None or date.fromisoformat(signal_date).isoformat() <= _OBSERVED:
        return previous
    name, asset, target = record
    allowed = ("unit",) if target == -1 else ("amplified", "amplified_signal")
    if (item.get("name") != name
            or item.get("classification_review") not in (None, "unreviewed", "issuer_review")
            or item.get("asset_class") not in (None, "Unknown", asset)
            or item.get("issuer_target") not in (None, target)
            or item.get("direction") not in (None, "unknown", "long" if target > 0 else "inverse")
            or item.get("leverage") not in (None, "unknown", *allowed)):
        return previous
    return dict(asset=asset, exposure="Inverse" if target == -1 else
                "Leveraged inverse" if target < -1 else "Leveraged",
                flagged=True, reviewed=True, basis="Dated disclosure",
                source=_SOURCE, effective=_OBSERVED, available=_OBSERVED)
