"""Dated, partial US event register. Amounts and ratios are separate from notices."""
from typing import NamedTuple


class Event(NamedTuple):
    code: str
    kind: str
    published: str
    first_blocked: str
    effective: str
    source: str
    successor: str = ""
    cusip: str = ""
    terms_known: str = ""
    usd: str = ""
    ratio: str = ""
    terms_source: str = ""


def register():
    notice = ("https://markets.financialcontent.com/pennwell.industriallaser/article/"
              "bizwire-2023-4-18-barclays-announces-the-redemption-of-21-ipath-etns")
    occ = "https://infomemo.theocc.com/infomemos?number="
    for pair in """OIL:06740P221 BCM:06740P114 GSP:06738C794 NIB:06739H313 LD:06739H263
        GAZ:06745T368 JJE:06746P530 JJC:06746P555 JO:06746P563 JJG:06746P522
        JJN:06746P480 BAL:06746P548 JJT:06746P431 SGG:06746P449 JJA:06746P589
        JJM:06746P514 JJU:06746P571 COW:06746P498 JJS:06746P456 JJP:06746P464
        PGM:06746P472""".split():
        code, cusip = pair.split(":")
        terms = dict(terms_known="2023-06-14", usd="35.6096",
                     terms_source=occ+"52627") if code == "NIB" else {}
        yield Event(code,"call","2023-04-18","2023-06-08","2023-06-14",notice,cusip=cusip,**terms)
    sec = "https://www.sec.gov/Archives/edgar/data/"
    for code,cusip in (("JHME","47804J701"),("JHMF","47804J404"),("JHMH","47804J503"),
                       ("JHMS","47804J875"),("JHMT","47804J602")):
        yield Event(code,"planned_liquidation","2022-09-22","2022-10-25","2022-10-26",
                    sec+"1478482/000113322822006500/jhmeetf-html5548_497k.htm",cusip=cusip)
    yield Event("PSDN","planned_liquidation","2023-08-08","2023-08-28","2023-09-01",
                sec+"1408970/000182912623005223/advisorshares-psdn_497.htm",cusip="00768Y354")
    # Conservative cutoff after the 2022 tender document identifies the ADS.
    yield Event("GET","non_fund","2022-10-31","2022-11-01","2022-11-01",
                sec+"1867325/000095010322018710/dp182845_sctot-exa1i.htm",cusip="37428A103")
    yield Event("SLY","merger","2023-06-09","2023-06-12","2023-06-12",occ+"52597",
                "SPSM","78464A813","2023-06-13",ratio="2.22299929",terms_source=occ+"52619")
    for old, suffix in zip("EWCO RCD RHS RYE RYF RYH RGI RTM EWRE RYT RYU".split(),"C D S G F H N M R T U".split()):
        yield Event(old,"rename","2023-05-17","2023-06-07","2023-06-07",
                    sec+"1209466/000119312523147103/d428859d497.htm","RSP"+suffix)
    yield Event("SPLG","rename","2025-10-22","2025-10-31","2025-10-31",
                "https://www.ssga.com/us/en/intermediary/library-content/products/fund-docs/etfs/"
                "us/information-schedules/ap-notice/notice-to-aps-ticker-fund-name-and-benchmark-"
                "index-name-changes-10-31-25.pdf","SPYM","78464A854")
    yield Event("RUSL","liquidation","2022-03-18","2022-03-04","2022-03-18",occ+"50205",
                cusip="25490K273",terms_known="2022-03-18",usd="2.46712",terms_source=occ+"50204")


def linkage(event, directory):
    row = directory.get(event.code)
    if not row or row["identities"] != 1 or not row["isin"]:
        return "missing_identity"
    if event.cusip and row["isin"][2:-1] != event.cusip:
        return "identifier_conflict"
    if event.kind == "rename" and directory.get(event.successor,{}).get("isin") != row["isin"]:
        return "check_successor"
    return "matched"


def blocked(event, prior, fill, avoid_pending=False):
    return event.published <= prior and (event.first_blocked <= fill or
            (avoid_pending and event.kind in ("call","liquidation","planned_liquidation","merger")))
