"""Entry-only evidence for the June 2024 S&P 500 additions.

The S&P announcement chooses the whole cohort before inspecting the directory.
Issuer 10-Q covers establish ticker, venue and share class. Pre-notice SEC
fund disclosures bridge share class to ISIN. The later archive only checks the
mapping and cannot backdate index membership or authorize a simulation.
"""

from datetime import date

from quantlab.explore import sessions_for


NOTICE = ("https://www.spglobal.com/spdji/en/documents/indexnews/announcements/"
          "20240607-1472747/1472747_finaljuneshuffle546.pdf")
ANNOUNCED = "2024-06-07"
KNOWN_ON = "2024-06-10"  # Next trading close after the Friday notice.
EFFECTIVE = "2024-06-24"  # Before the open.
_SEC = "https://www.sec.gov/Archives/edgar/data/"
# Exact directory name, venue, ISIN, common stock class, 10-Q filing date
# and cover, N-PORT public date and filing. No current activity filter.
EVIDENCE = {
    "CRWD": ("Crowdstrike Holdings Inc", "NASDAQ", "US22788C1053", "Class A",
             "2024-06-05", "1535527/000153552724000013/crwd-20240430.htm",
             "2024-05-28", "1100663/000175272424123302/xslFormNPORT-P_X01/primary_doc.xml"),
    "GDDY": ("Godaddy Inc", "NYSE", "US3802371076", "Class A",
             "2024-05-03", "1609711/000160971124000072/gddy-20240331.htm",
             "2024-05-29", "36405/000175272424126353/xslFormNPORT-P_X01/primary_doc.xml"),
    "KKR": ("KKR & Co. Inc.", "NYSE", "US48251W1045", "Common",
            "2024-05-09", "1404912/000140491224000011/kkr-20240331.htm",
            "2024-05-23", "356476/000114554924028635/primary_doc.xml"),
}


def verify(db, *, session=EFFECTIVE, as_of=EFFECTIVE):
    """Require a complete US listing directory from the verified pilot projection.

    Each eligible bit covers only addition identity at the specified session.
    Evidence does not establish prices, later listings or the remaining index.
    """
    closes = sessions_for(date.fromisoformat(KNOWN_ON), date.fromisoformat(EFFECTIVE))
    matches = db.execute("""
        WITH us AS (
            SELECT code,name,venue,isin,asset_class,currency,addressable,
                   count(*) OVER (PARTITION BY upper(trim(isin))) AS uses
            FROM listings WHERE market='US'
        )
        SELECT * FROM us WHERE code IN (SELECT unnest(?))
    """, [list(EVIDENCE)]).fetchall()
    result = {}
    for code, data in EVIDENCE.items():
        name, venue, isin, share_class, filed, cover, reported, holdings = data
        rows = [r[1:] for r in matches if r[0] == code]
        blockers = []
        if session != EFFECTIVE or as_of not in closes:
            blockers.append("Outside the June addition evidence")
        if not max(filed, reported) <= ANNOUNCED < KNOWN_ON <= EFFECTIVE:
            blockers.append("Invalid publication chronology")
        if len(rows) != 1:
            blockers.append("Missing or reused ticker")
        elif rows[0] != (name, venue, isin, "Common Stock", "USD", True, 1):
            blockers.append("Changed or ambiguous listing identity")
        result[code] = dict(
            eligible=not blockers, blockers=blockers, ticker=code, name=name, venue=venue,
            isin=isin, security_id=isin, listing_id=venue+"."+isin, share_class=share_class,
            index="S&P 500", announced=ANNOUNCED, known_on=KNOWN_ON, effective=EFFECTIVE,
            session=session, as_of=as_of, filing_date=filed, holdings_filed=reported,
            sources=[NOTICE+"#page=1", NOTICE+"#page=2", _SEC+cover, _SEC+holdings],
            scope="addition_at_entry_only", research_authorized=False,
        )
    return result
