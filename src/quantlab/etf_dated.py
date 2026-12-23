"""Last publicly evidenced ETF objective at a signal close.

Directory names are exact identity guards only. Dates and exposures come from
the linked disclosures. A filing date without intraday timing is usable only
on a later day. A prospectus date establishes an as-of date, not inception.
Carrying the last observation forward cannot prove uninterrupted mandates.
"""
from datetime import date

from quantlab.mandate_history import SOURCES


# (public date, first applicable date, source). SEC filing directories provide
# publication dates, e.g. https://www.sec.gov/Archives/edgar/data/1174610/000119312520256505/
_OIL = ("2020-09-10", "2020-09-17",
        "https://www.sec.gov/Archives/edgar/data/1415311/000119312520242364/d914979d424b3.htm")
_COMMODITY_FX = ("2021-03-30", "2021-03-30",
                 "https://www.sec.gov/Archives/edgar/data/1415311/000119312521099534/d898074d424b3.htm")
_NASDAQ = ("2020-09-28", "2020-10-01",
           "https://www.sec.gov/Archives/edgar/data/1174610/000119312520256505/d76125d497k.htm")
_DIREXION = ("2020-03-27", "2020-04-01", SOURCES["direxion"])
_VIX = ("2018-02-26", "2018-02-28", SOURCES["proshares"])

# The matched matrix name does not supply a historical multiplier. Each signed
# target below comes from the associated dated prospectus or issuer notice.
_RECORDS = {
    "UCO": ("ProShares Ultra Bloomberg Crude Oil", "Commodity", 2, _OIL),
    "SCO": ("ProShares UltraShort Bloomberg Crude Oil", "Commodity", -2, _OIL),
    "BOIL": ("ProShares Ultra Bloomberg Natural Gas", "Commodity", 2, _COMMODITY_FX),
    "KOLD": ("ProShares UltraShort Bloomberg Natural Gas", "Commodity", -2, _COMMODITY_FX),
    "GLL": ("ProShares UltraShort Gold", "Commodity", -2, _COMMODITY_FX),
    "ZSL": ("ProShares UltraShort Silver", "Commodity", -2, _COMMODITY_FX),
    "YCS": ("ProShares UltraShort Yen", "Currency", -2, _COMMODITY_FX),
    "EUO": ("ProShares UltraShort Euro", "Currency", -2, _COMMODITY_FX),
    "ULE": ("ProShares Ultra Euro", "Currency", 2, _COMMODITY_FX),
    "SQQQ": ("ProShares UltraPro Short QQQ", "Equity", -3, _NASDAQ),
    "ERX": ("Direxion Daily Energy Bull 2X Shares", "Equity", 2, _DIREXION),
    "ERY": ("Direxion Daily Energy Bear 2X Shares", "Equity", -2, _DIREXION),
    "BRZU": ("Direxion Daily MSCI Brazil Bull 2X Shares", "Equity", 2, _DIREXION),
    "DRIP": ("Direxion Daily S&P Oil & Gas Exp. & Prod. Bear 2X Shares", "Equity", -2, _DIREXION),
    "DUST": ("Daily Gold Miners Index Bear 2X ETF", "Equity", -2, _DIREXION),
    "NUGT": ("Direxion Daily Gold Miners Index Bull 2X Shares", "Equity", 2, _DIREXION),
    "JNUG": ("Direxion Daily Junior Gold Miners Index Bull 2X Shares", "Equity", 2, _DIREXION),
    "JDST": ("Direxion Daily Junior Gold Miners Index Bear 2X Shares", "Equity", -2, _DIREXION),
    "SVXY": ("ProShares Short VIX Short-Term Futures ETF", "Volatility", -.5, _VIX),
    "UVXY": ("ProShares Ultra VIX Short-Term Futures ETF", "Volatility", 1.5, _VIX),
}


def classify(item, signal_date):
    """Return unknown if publication, effective date or identity checks fail."""
    day = date.fromisoformat(signal_date).isoformat()
    unknown = dict(asset="Unknown", exposure="Unknown", flagged=False, reviewed=False,
                   basis="Unknown", source=None, effective=None, available=None)
    record = _RECORDS.get(item.get("code"))
    if record is None:
        return unknown
    name, asset, target, (available, effective, source) = record
    if day <= available or day < effective:
        return unknown
    allowed = ("amplified", "amplified_signal") if abs(target) > 1 else ("fractional",)
    if (item.get("name") != name
            or item.get("classification_review") not in (None, "unreviewed", "issuer_review")
            or item.get("asset_class") not in (None, "Unknown", asset)
            or item.get("issuer_target") not in (None, target)
            or item.get("direction") not in (None, "unknown", "long" if target > 0 else "inverse")
            or item.get("leverage") not in (None, "unknown", *allowed)):
        return unknown
    exposure = "Leveraged" if target > 0 else "Leveraged inverse" if target < -1 else "Inverse"
    return dict(asset=asset, exposure=exposure, flagged=True, reviewed=True,
                basis="Dated disclosure", source=source, effective=effective, available=available)
