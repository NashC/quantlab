"""Trace S&P 500 changes and separate merger and listing evidence for 2023–25.

Gross terms per eligible common share from closing 8-Ks (Items 2.01 and
3.01). Rights to consideration exclude taxes, exceptions, withholding and
fractional processing. No assumption of delivery, reinvestment or write-off.
The SEC acceptance timestamps are Eastern. A filing is available here only
from the next XNYS session, regardless of its intraday arrival time.
"""
import argparse
from datetime import date, datetime, timedelta
import json
from typing import NamedTuple

from quantlab.calendar import xnys
from quantlab.stock_membership_events import membership_events


class _Exit(NamedTuple):
    issuer: str
    venue: str
    closed: str
    accepted: str
    cash: str | None
    ratio: str | None
    successor: str | None
    listing_evidence: str
    filing: str


# Join on symbol AND index effective date. The latter is not a settlement date.
_EXITS = {
    ("ATVI", "2023-10-18"): _Exit(
        "Activision Blizzard", "NASDAQ", "2023-10-13", "2023-10-13 08:34:52",
        "95.00", None, None, "requested",
        "718877/000110465923108985/tm2328253d1_8k.htm"),
    # June's index deletion preceded the December merger by six months.
    ("DISH", "2023-06-20"): _Exit(
        "DISH Network Corporation", "NASDAQ", "2023-12-31", "2024-01-02 07:14:20",
        None, "0.350877", "EchoStar Class A common stock (SATS)", "cessation_announced",
        "1001082/000110465924000088/tm2333859d17_8k.htm"),
    ("PXD", "2024-05-08"): _Exit(
        "Pioneer Natural Resources", "NYSE", "2024-05-03", "2024-05-03 08:56:04",
        None, "2.3234", "Exxon Mobil", "form_25_filed",
        "1038357/000119312524130052/d803313d8k.htm"),
    ("MRO", "2024-11-26"): _Exit(
        "Marathon Oil", "NYSE", "2024-11-22", "2024-11-22 16:23:38",
        None, "0.2550", "ConocoPhillips", "requested",
        "101778/000110465924122113/tm2428994d1_8k.htm"),
    ("CTLT", "2024-12-23"): _Exit(
        "Catalent", "NYSE", "2024-12-18", "2024-12-18 09:49:29",
        "63.50", None, None, "suspended_before_open",
        "1596783/000119312524280922/d902883d8k.htm"),
    ("DFS", "2025-05-19"): _Exit(
        "Discover Financial Services", "NYSE", "2025-05-18", "2025-05-19 07:29:22",
        None, "1.0192", "Capital One", "requested",
        "1393612/000119312525122107/d928199d8k.htm"),
    ("JNPR", "2025-07-09"): _Exit(
        "Juniper Networks", "NYSE", "2025-07-02", "2025-07-02 08:40:45",
        "40.00", None, None, "requested",
        "1043604/000119312525154400/d912160d8k.htm"),
    ("ANSS", "2025-07-18"): _Exit(
        "ANSYS", "NASDAQ", "2025-07-17", "2025-07-17 09:09:11",
        "199.91", "0.3399", "Synopsys", "issuer_reports_delisted",
        "1013462/000114036125026141/ef20052066_8k.htm"),
    ("HES", "2025-07-23"): _Exit(
        "Hess", "NYSE", "2025-07-18", "2025-07-18 08:45:11",
        None, "1.025", "Chevron", "suspended_before_open",
        "4447/000095014225001950/eh250651090_8k.htm"),
    ("WBA", "2025-08-28"): _Exit(
        "Walgreens Boots Alliance", "NASDAQ", "2025-08-28", "2025-08-28 09:14:30",
        "11.45", None, None, "suspended_before_open",
        "1618921/000119312525190603/d87240d8k.htm"),
    ("IPG", "2025-11-28"): _Exit(
        "Interpublic Group", "NYSE", "2025-11-26", "2025-11-26 16:51:50",
        None, "0.344", "Omnicom", "requested",
        "51644/000119312525300704/d89931d8k.htm"),
    ("K", "2025-12-11"): _Exit(
        "Kellanova", "NYSE", "2025-12-11", "2025-12-11 08:23:30",
        "83.50", None, None, "requested",
        "55067/000119312525315130/d90636d8k.htm"),
}


# An exchange suspension is evidence about a listing. It does not establish
# the legal cancellation, market value or final recovery of the common stock.
_NASDAQ = ("https://ir.nasdaq.com/news-releases/news-release-details/"
           "delisting-securities-pingtan-marine-enterprise-ltd-srax-inc-svb")
_NYSE = ("https://ir.theice.com/press/news-details/2023/"
         "NYSE-to-Suspend-Trading-Immediately-in-First-Republic-Bank-FRC-"
         "and-Commence-Delisting-Proceedings/default.aspx")


class _ListingNotice(NamedTuple):
    issuer: str
    venue: str
    published: str
    status: str
    confirmed_suspension: str | None
    source: str


_LISTING_ONLY = {
    ("SBNY", "2023-03-15"): _ListingNotice(
        "Signature Bank", "NASDAQ", "2023-04-28", "suspension_confirmed", "2023-03-28", _NASDAQ),
    ("SIVB", "2023-03-15"): _ListingNotice(
        "SVB Financial Group", "NASDAQ", "2023-04-28", "suspension_confirmed", "2023-03-28", _NASDAQ),
    ("FRC", "2023-05-04"): _ListingNotice(
        "First Republic Bank", "NYSE", "2023-05-02", "immediate_suspension_announced", None, _NYSE),
}


def _available(calendar, published):
    return calendar.date_to_session(published + timedelta(days=1), direction="next").date().isoformat()


def _listing_notices(calendar, as_of, symbol):
    notices = {}
    for key, notice in _LISTING_ONLY.items():
        code, _ = key
        if (symbol is not None and code != symbol) or notice.published >= as_of:
            continue
        available = _available(calendar, date.fromisoformat(notice.published))
        if available > as_of:
            continue
        if notice.confirmed_suspension and notice.confirmed_suspension > notice.published:
            raise ValueError("Unconfirmed future suspension")
        notices[key] = dict(symbol=code, **notice._asdict(), available=available,
                            delisting_effective=None, settlement=None, bookable=False,
                            gaps=["security_identity", "final_delisting", "shareholder_recovery"])
    return notices


def _terms(code, record, available):
    cik, accession, _ = record.filing.split("/")
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/"
    index = f"{accession[:10]}-{accession[10:12]}-{accession[12:]}-index.htm"
    contingent = None
    if code == "WBA":
        contingent = dict(name="Divested Asset Proceed Right", units="1",
                          maximum_usd="3.00", realized_usd=None)
    gaps = ["security_identity", "broker_settlement"]
    if record.ratio:
        gaps.extend(["successor_security_identity", "fractional_settlement"])
    if contingent:
        gaps.append("contingent_proceeds")
    return dict(symbol=code, issuer=record.issuer, venue=record.venue, merger_closed=record.closed,
                accepted_et=record.accepted, available=available,
                filing=base + record.filing.split("/")[-1], filing_index=base + index,
                listing_evidence=record.listing_evidence,
                suspension_before_open=record.closed if record.listing_evidence == "suspended_before_open" else None,
                cash_usd=record.cash, successor=record.successor, successor_units=record.ratio,
                contingent=contingent, settlement=None, bookable=False, gaps=gaps)


def report(as_of: str, *, symbol: str | None = None) -> dict:
    """Return effective notices and independently visible merger and exchange evidence.

    Keep even a merger that precedes its associated index removal. Do not
    disclose that future removal in the earlier report. Never impute a
    corporate exit from an index deletion alone.
    """
    history = membership_events(as_of, symbol=symbol)
    calendar = xnys(date(2023, 1, 1), date(2025, 12, 31))
    listings = _listing_notices(calendar, as_of, symbol)
    terms = {}
    for key, record in _EXITS.items():
        code, _ = key
        if symbol is not None and symbol != code:
            continue
        filed = datetime.fromisoformat(record.accepted).date()
        if filed.isoformat() >= as_of:
            continue
        if record.closed > filed.isoformat():
            raise ValueError("Merger filing predates completion")
        available = _available(calendar, filed)
        if available <= as_of:
            terms[key] = _terms(code, record, available)
    if terms.keys() & listings.keys():
        raise ValueError("Conflicting merger and listing-only evidence")
    entries, removals = [], []
    for row in history["events"]:
        if row["added"]:
            entries.append(row)
        else:
            key = (row["symbol"], row["effective"])
            evidence, listing = terms.get(key), listings.get(key)
            status = "gross_terms_only" if evidence else "listing_only" if listing else "unknown"
            removals.append(dict(**row, merger_filing=evidence["filing"] if evidence else None,
                                 exchange_notice=listing["source"] if listing else None,
                                 exit_status=status, bookable=False))
    matched = sum(row["exit_status"] != "unknown" for row in removals)
    return dict(schema=2, as_of=as_of, symbol=symbol, entries=entries, removals=removals,
                exit_evidence=list(terms.values()), listing_evidence=list(listings.values()),
                roster=None, complete=False,
                gaps=history["gaps"], research_authorized=False, eligible_for_backtest=False,
                summary=dict(entries=len(entries), removals=len(removals), filings=len(terms),
                             listing_only_removals=sum(r["exit_status"] == "listing_only" for r in removals),
                             matched_removals=matched, unclassified_removals=len(removals)-matched,
                             verified_settlements=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("as_of")
    parser.add_argument("--symbol")
    args = parser.parse_args()
    print(json.dumps(report(args.as_of, symbol=args.symbol), sort_keys=True))
