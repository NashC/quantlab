"""Offline, separately funded scheduled addition events. No continuing membership claim."""
from datetime import date, timedelta
import json

from quantlab import additions_pilot as pilot, dated_additions, pilot_projection
from quantlab.calendar import xnys
from quantlab.codec import json_bytes
from quantlab.historian import require

SESSIONS = (
    "2023-03-20", "2023-06-20", "2023-09-18", "2023-12-18",
    "2024-03-18", "2024-06-24", "2024-09-23", "2024-12-23",
    "2025-03-24", "2025-06-23", "2025-09-22", "2025-12-22",
)
SEC = "https://www.sec.gov/Archives/edgar/data/"
# Event-specific ticker and class on the issuer cover, plus an earlier independent
# fund disclosure for the ISIN. Each known-by date conservatively covers both
# filings. BX's old directory name is documented by its 10-K.
IDENTITIES = {
    "FICO": ("2023-03-20", "Fair Isaac Corporation", "NYSE", "US3032501047", "Common",
             "2023-01-26", "814547/000081454723000004/fico-20221231.htm",
             "102756/000175272422194814/primary_doc.xml"),
    "PANW": ("2023-06-20", "Palo Alto Networks Inc", "NASDAQ", "US6974351057", "Common",
             "2023-02-22", "1327567/000132756723000006/panw-20230131.htm",
             "887340/000175272422269220/primary_doc.xml"),
    "ABNB": ("2023-09-18", "Airbnb Inc", "NASDAQ", "US0090661010", "Class A",
             "2023-08-03", "1559720/000155972023000015/abnb-20230630.htm",
             "887340/000175272422195311/primary_doc.xml"),
    "BX": ("2023-09-18", "Blackstone Group Inc", "NYSE", "US09260D1072", "Common",
           "2023-08-04", "1393818/000119312523203835/d868231d10q.htm",
           "810695/000175272422194126/primary_doc.xml",
           "1393818/000119312523048733/d459795d10k.htm"),
    "UBER": ("2023-12-18", "Uber Technologies Inc", "NYSE", "US90353T1007", "Common",
             "2023-11-07", "1543151/000154315123000039/uber-20230930.htm",
             "35402/000175272422265060/primary_doc.xml"),
    "JBL": ("2023-12-18", "Jabil Inc.", "NYSE", "US4663131039", "Common",
            "2023-10-20", "898293/000119312523259599/d533726d10k.htm",
            "1768666/000175272422267599/primary_doc.xml"),
    "BLDR": ("2023-12-18", "Builders FirstSource Inc", "NYSE", "US12008R1077", "Common",
             "2023-11-01", "1316835/000095017023057261/bldr-20230930.htm",
             "898745/000175272421008113/primary_doc.xml"),
    "SMCI": ("2024-03-18", "Super Micro Computer Inc", "NASDAQ", "US86800U1043", "Common",
             "2024-02-02", "1375365/000137536524000011/smci-20231231.htm",
             "315754/000114554922029147/primary_doc.xml"),
    "DECK": ("2024-03-18", "Deckers Outdoor Corporation", "NYSE", "US2435371073", "Common",
             "2024-02-05", "910521/000091052124000007/deck-20231231.htm",
             "1518042/000175272422192867/primary_doc.xml"),
    "PLTR": ("2024-09-23", "Palantir Technologies Inc.", "NYSE", "US69608A1088", "Class A",
             "2024-08-06", "1321655/000132165524000135/pltr-20240630.htm",
             "36405/000175272422200781/primary_doc.xml"),
    # The August quarter report appeared after the rebalance announcement.
    "DELL": ("2024-09-23", "Dell Technologies Inc", "NYSE", "US24703L2025", "Class C",
             "2024-06-11", "1571996/000157199624000062/dell-20240503.htm",
             "1413032/000114554922049341/primary_doc.xml"),
    "ERIE": ("2024-09-23", "Erie Indemnity Company", "NASDAQ", "US29530P1021", "Class A",
             "2024-07-25", "922621/000092262124000019/erie-20240630.htm",
             "837274/000175272422187923/primary_doc.xml"),
    # The archive retained the predecessor's label. The conversion and merger
    # filings link it to the common stock, which has its own verified ISIN.
    "APO": ("2024-12-23", "Apollo Global Management LLC Class A", "NYSE", "US03769M1062", "Common",
            "2024-11-06", "1858681/000185868124000120/apo-20240930.htm",
            "1518042/000175272422192867/primary_doc.xml",
            "1411494/000119312519238190/d777305d8k.htm",
            "1411494/000141149422000014/apo-20211231.htm"),
    "WDAY": ("2024-12-23", "Workday Inc", "NASDAQ", "US98138H1014", "Class A",
             "2024-08-28", "1327811/000132781124000165/wday-20240731.htm",
             "837274/000175272422260326/primary_doc.xml"),
    "DASH": ("2025-03-24", "DoorDash, Inc. Class A Common Stock", "NASDAQ", "US25809K1051", "Class A",
             "2025-02-14", "1792789/000162828025005715/dash-20241231.htm",
             "1413032/000114554922070062/primary_doc.xml"),
    "TKO": ("2025-03-24", "TKO Group Holdings, Inc.", "NYSE", "US87256C1018", "Class A",
            "2025-02-26", "1973266/000095017025027778/tko-20241231.htm",
            "1100663/000175272424038607/xslFormNPORT-P_X01/primary_doc.xml"),
    "WSM": ("2025-03-24", "Williams-Sonoma Inc", "NYSE", "US9699041011", "Common",
            "2024-11-22", "719955/000162828024048978/wsm-20241027.htm",
            "786035/000175272422128802/xslFormNPORT-P_X01/primary_doc.xml"),
    # The 10-K distinguishes CHK's successor from the three warrants. The
    # archive repeats the common-stock ISIN on all five listings, still blocked.
    "EXE": ("2025-03-24", "Expand Energy Corporation", "NASDAQ", "US1651677353", "Common",
            "2025-02-26", "895126/000089512625000021/exe-20241231.htm",
            "790166/000175272424268278/xslFormNPORT-P_X01/primary_doc.xml"),
    "APP": ("2025-09-22", "Applovin Corp", "NASDAQ", "US03831W1080", "Class A",
            "2025-08-06", "1751008/000175100825000072/app-20250630.htm",
            "1444822/000175272422264729/primary_doc.xml"),
    "HOOD": ("2025-09-22", "Robinhood Markets Inc", "NASDAQ", "US7707001027", "Class A",
             "2025-07-30", "1783879/000178387925000251/hood-20250630.htm",
             "1026634/000175272423044040/xslFormNPORT-P_X01/primary_doc.xml"),
    "EME": ("2025-09-22", "EMCOR Group Inc", "NYSE", "US29084Q1004", "Common",
            "2025-07-31", "105634/000010563425000046/eme-20250630.htm",
            "710826/000175272422200188/primary_doc.xml"),
    # NYSE ordinary shares replaced ADSs in 2023. CRHCF also used the ordinary
    # ISIN. The final OTC bar is not evidence of termination of that listing.
    "CRH": ("2025-12-22", "CRH PLC", "NYSE", "IE0001827041", "Ordinary",
            "2025-11-05", "849395/000162828025049574/crh-20250930.htm",
            "822671/000086939222000387/primary_doc.xml",
            "849395/000119312523241146/d550111d6k.htm",
            "1510337/000114554923049458/xslFormNPORT-P_X01/primary_doc.xml"),
    "CVNA": ("2025-12-22", "Carvana Co", "NYSE", "US1468691027", "Class A",
             "2025-10-29", "1690820/000169082025000353/cvna-20250930.htm",
             "1795351/000175272422188503/xslFormNPORT-P_X01/primary_doc.xml"),
    "FIX": ("2025-12-22", "Comfort Systems USA Inc", "NYSE", "US1999081045", "Common",
            "2025-10-23", "1035983/000110465925101821/fix-20250930x10q.htm",
            "1126087/000175272422200167/primary_doc.xml"),
    "SPY": (None, None, "NYSE ARCA", "US78462F1030", "ETF",
            "2022-12-31", "884394/000119312522293237/d309469dn30d.htm",
            "1683471/000114554922033112/primary_doc.xml"),
}


def _identity(db, code, announced):
    _, name, venue, isin, share, public_by, *sources = IDENTITIES[code]
    require(max(public_by, "2022-12-31") < announced, f"{code} evidence too late")
    # Later identifiers can reconcile the archive only. They never replace
    # the decision-date security or authorize changes during the holding period.
    listing_isin, listing_venue = isin, venue
    archive = {}
    if code == "SMCI":
        listing_isin = "US86800U3023"
        split = db.execute("""SELECT ex_date::VARCHAR,terms FROM splits JOIN receipts USING(id)
            WHERE market='US' AND code='SMCI' AND ex_date>='2024-03-18'""").fetchall()
        require(split == [("2024-10-01", "10.000000/1.000000")], "SMCI identifier change unverified")
        archive = dict(archive_isin=listing_isin, split_session="2024-10-01", archive_sources=[
            "https://s204.q4cdn.com/707617056/files/doc_downloads/Super-Micro-Computer-IRS-Form-8937.pdf",
            SEC + "1375365/000137536525000006/smci-20241231.htm",
            "https://www.wienerborse.at/en/news/vienna-stock-exchange-news/"
            "super-micro-computer-stock-split-isin-change-10072024/",
        ])
    if code == "PLTR":
        # The later 10-K confirms the move after the entire event window.
        # Keep the NYSE venue on the dated security and the later venue separate.
        listing_venue = "NASDAQ"
        archive = dict(archive_venue=listing_venue, transfer_session="2024-11-26",
                       archive_sources=[SEC + "1321655/000132165525000022/pltr-20241231.htm"])
    if code == "APO":
        archive = dict(archive_name=name)
    rows = db.execute("""SELECT code,name,venue,isin,asset_class,currency,addressable
        FROM listings WHERE market='US' AND (upper(trim(code))=? OR upper(trim(isin)) IN (?,?))""",
        [code, isin, listing_isin]).fetchall()
    if len(rows) > 1:
        matches = ", ".join(sorted(f"{row[0]} ({row[2]})" for row in rows))
        raise ValueError(f"{code} ambiguous identity across listings: {matches}")
    expected = "ETF" if code == "SPY" else "Common Stock"
    require(len(rows) == 1 and rows[0][0] == code and
            rows[0][2:] == (listing_venue, listing_isin, expected, "USD", True) and
            (not name or " ".join((rows[0][1] or "").split()) == name),
            f"{code} missing, changed or ambiguous identity")
    issuer = "Apollo Global Management, Inc." if code == "APO" else rows[0][1]
    return dict(ticker=code, name=issuer, isin=isin, share_class=share, venue=venue, **archive,
                known_by=public_by, sources=[SEC + path for path in sources])


def _execute(db, effective, symbols, announced):
    start = date.fromisoformat(effective)
    end = start + timedelta(days=45)
    days = [s.date().isoformat() for s in xnys(start, end).sessions_in_range(start, end)[:22]]
    require(len(days) == 22 and days[0] == effective, "Invalid effective session")
    if effective == dated_additions.EFFECTIVE:
        evidence = dated_additions.verify(db)
        require(announced == dated_additions.ANNOUNCED and
                all(row["eligible"] for row in evidence.values()), "Unverified June identity")
    else:
        evidence = {k: _identity(db, k, announced) for k in symbols}
    evidence["SPY"] = _identity(db, "SPY", announced)
    from quantlab.stock_cash_events import TERMS
    codes = [*symbols,"SPY"]
    dividends = [] if any(s in codes and days[0]<=d<=days[-1] for s,d in TERMS) else None
    prices, warnings = pilot._validated_prices(db,codes,days,dividends=dividends)
    if dividends:
        from quantlab.stock_rebalance import simulate
        additions = simulate(days,{s:prices[s] for s in symbols},dict.fromkeys(symbols,1),
                             len(days),5,events=dividends)
    else:
        additions = pilot.account(prices,symbols,days)
    return dict(days=days, purchase=days[1], sale=days[-1], decision=effective, fee_bp=5,
                evidence=evidence, disclosures=warnings, prices=prices,
                receipts=dict(db.execute("SELECT job,sha256 FROM receipts ORDER BY job").fetchall()),
                additions=additions, **({"dividends":dividends} if dividends else {}),
                benchmark=pilot.account(prices, ["SPY"], days))


def _screen(effective, notice):
    symbols = list(notice.get("added", []))
    row = dict(effective=effective, symbols=symbols, state="BLOCKED", reasons=[],
               announced=notice.get("announced"), source=notice.get("source"),
               receipt_lineage=pilot_projection.LINEAGE, research_authorized=False,
               prior_pilot=effective == dated_additions.EFFECTIVE)
    try:
        require(notice.get("verified") is True and row["source"] and row["announced"] and
                date.fromisoformat(row["announced"]) < date.fromisoformat(effective),
                "No verified advance notice")
        removed = notice.get("removed")
        require(isinstance(removed,list) and len(removed)==len(symbols)
                and len(set(removed + symbols)) == 2*len(symbols)
                and row["source"].startswith("https://press.spglobal.com/"+row["announced"]+"-"),
                "Incomplete or inconsistent rebalance notice")
        row["removed"] = removed
        expected = {k for k, data in IDENTITIES.items() if data[0] == effective}
        if row["prior_pilot"]:
            expected = set(dated_additions.EVIDENCE)
        if not symbols and not expected:
            row["state"] = "EMPTY"
            return row
        require(len(symbols) == len(set(symbols)), "Duplicate additions")
        mismatch = set(symbols) ^ expected
        require(not mismatch, "Dated identity coverage mismatch for " + ", ".join(sorted(mismatch)))
        with pilot_projection.open_panel([*symbols, "SPY"]) as db:
            result = _execute(db, effective, symbols, row["announced"])
        row.update(state="COMPLETE", **json.loads(json_bytes(result)))
    except ValueError as exc:
        row["reasons"].append(str(exc))
    return row


def run():
    """Retain the full frozen denominator even when a quarter lacks a notice."""
    from quantlab.stock_notices import NOTICES
    return [_screen(day, NOTICES.get(day, {})) for day in SESSIONS]
