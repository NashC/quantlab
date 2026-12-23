"""Compare visible merger rights with independent acquirer disclosures.

Amounts below are aggregate issuer figures, never amounts to post to a
portfolio. A report period, acquisition date, and the date an investor can
trade delivered securities are distinct. Unknown dates stay unknown.
"""
import argparse
from datetime import date, datetime
from fractions import Fraction
import json
from typing import NamedTuple

from quantlab import stock_historical_exits as exits
from quantlab.calendar import xnys


class _Disclosure(NamedTuple):
    accepted_et: str
    filed: str
    period_end: str
    path: str
    shares: int | None
    cash_usd: int | None
    basis: str
    issuance_on: str | None = None


# Each record binds the acquirer evidence to the target and the exact close.
# The dates of issuer action below are stated by the acquirer. We do not
# generally substitute a transaction close for the date of issuance.
_DISCLOSURES = {
    ("PXD", "2024-05-03"): _Disclosure(
        "2024-08-05 13:15:44", "2024-08-05", "2024-06-30",
        "34088/000003408824000050/xom-20240630.htm", 545_000_000, None,
        "ExxonMobil reported shares issued in the May 3 transaction, in millions.",
        "2024-05-03"),
    ("MRO", "2024-11-22"): _Disclosure(
        "2025-02-18 14:48:53", "2025-02-18", "2024-12-31",
        "1163165/000116316525000012/cop-20241231.htm", 143_000_000, None,
        "ConocoPhillips reported approximate shares issued at closing.", "2024-11-22"),
    ("DFS", "2025-05-18"): _Disclosure(
        "2025-07-30 17:57:05", "2025-07-31", "2025-06-30",
        "927628/000092762825000247/R10.htm", 256_497_213, None,
        "Capital One reported common treasury shares reissued after fractional adjustments."),
    ("JNPR", "2025-07-02"): _Disclosure(
        "2025-09-04 08:27:05", "2025-09-04", "2025-07-31",
        "1645590/000164559025000101/hpe-20250731.htm", None, 13_400_000_000,
        "HPE reported approximate cash paid for the acquisition."),
    ("ANSS", "2025-07-17"): _Disclosure(
        "2025-09-09 16:33:44", "2025-09-09", "2025-07-31",
        "883241/000088324125000024/snps-20250731.htm", 30_000_000, 17_613_185_000,
        "Synopsys reported shares in millions and cash in thousands including fractional proceeds."),
    ("HES", "2025-07-18"): _Disclosure(
        "2025-11-06 11:29:11", "2025-11-06", "2025-09-30",
        "93410/000009341025000108/cvx-20250930.htm", 301_250_000, None,
        "Chevron reported July issuance in millions, excluding earlier open-market purchases."),
}


def _audit(terms, as_of, calendar):
    key = terms["symbol"], terms["merger_closed"]
    row = _DISCLOSURES.get(key)
    if row is None or row.filed >= as_of:
        return None
    accepted = datetime.fromisoformat(row.accepted_et).date()
    filed = date.fromisoformat(row.filed)
    if not date.fromisoformat(key[1]) <= date.fromisoformat(row.period_end) <= accepted <= filed:
        raise ValueError("Inconsistent acquirer report dates")
    # Capital One was accepted after hours on July 30 but filed July 31.
    available = exits._available(calendar, filed)
    if available > as_of:
        return None
    if (row.issuance_on and not key[1] <= row.issuance_on <= row.period_end
            or (row.shares is None) != (terms["successor_units"] is None)
            or (row.cash_usd is None) != (terms["cash_usd"] is None)):
        raise ValueError("Inconsistent acquirer consideration")
    if any(n is not None and (type(n) is not int or n <= 0) for n in (row.shares, row.cash_usd)):
        raise ValueError("Invalid aggregate consideration")
    if row.issuance_on is not None and (row.shares is None or
            date.fromisoformat(row.issuance_on).isoformat() != row.issuance_on):
        raise ValueError("Invalid share issuance")
    cik, accession, _ = row.path.split("/")
    base = "https://www.sec.gov/Archives/edgar/data/"
    index = f"{accession[:10]}-{accession[10:12]}-{accession[12:]}-index.htm"
    result = dict(accepted_et=row.accepted_et, filed=row.filed, available=available,
                  period_end=row.period_end, source=base + row.path,
                  filing_index=f"{base}{cik}/{accession}/{index}",
                  issuer_share_issuance_on=row.issuance_on, issuer_cash_payment_on=None,
                  reported_shares=row.shares, reported_cash_usd=row.cash_usd, basis=row.basis)
    if key[0] == "DFS":
        # Note 2 reports whole shares. The exact product has a residual of
        # 0.008 share. No cash value follows from this aggregate reconciliation.
        gross = 251_679_740 * Fraction(terms["successor_units"])
        if round(gross) != 256_511_991 or round(gross) - 14_778 != row.shares:
            raise ValueError("Discover consideration does not reconcile")
        result["share_bridge"] = dict(target_shares=251_679_740, ratio=terms["successor_units"],
                                      gross_rounded=round(gross), fractional_adjustment=14_778,
                                      net_reissued=row.shares)
    return result


def report(as_of: str, *, symbol: str | None = None) -> dict:
    """Retain unclassified removals and show only evidence then available."""
    history = exits.report(as_of, symbol=symbol)
    calendar = xnys(date(2023, 1, 1), date(2025, 12, 31))
    rows = []
    for source in history["exit_evidence"]:
        audit = _audit(source, as_of, calendar)
        rows.append(dict(symbol=source["symbol"], entitlement=source,
                         aggregate_confirmation=audit, listing_notice=None))
    for source in history["listing_evidence"]:
        rows.append(dict(symbol=source["symbol"], entitlement=None,
                         aggregate_confirmation=None, listing_notice=source))
    for row in rows:
        row.update(cash_credit_on=None, shares_delivered_on=None, settlement=None, bookable=False)
    confirmed = [r["aggregate_confirmation"] for r in rows if r["aggregate_confirmation"]]
    unknown = [r for r in history["removals"] if r["exit_status"] == "unknown"]
    return dict(schema=1, as_of=as_of, symbol=symbol, rows=rows, unknown_removals=unknown,
                gaps=history["gaps"], complete=False, research_authorized=False,
                eligible_for_backtest=False,
                summary=dict(entitlements=len(history["exit_evidence"]),
                             listing_only=len(history["listing_evidence"]),
                             unclassified_removals=len(unknown),
                             issuer_confirmations=len(confirmed),
                             dated_issuances=sum(r["issuer_share_issuance_on"] is not None
                                                 for r in confirmed),
                             broker_settlements=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("as_of")
    parser.add_argument("--symbol")
    args = parser.parse_args()
    print(json.dumps(report(args.as_of, symbol=args.symbol), sort_keys=True))
