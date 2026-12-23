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
# fund disclosure for the ISIN. 2022-12-31 bounds the 2022 public filings below,
# not their portfolio dates. BX's old directory name is documented by its 10-K.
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
    "SPY": (None, None, "NYSE ARCA", "US78462F1030", "ETF",
            "2022-12-31", "884394/000119312522293237/d309469dn30d.htm",
            "1683471/000114554922033112/primary_doc.xml"),
}


def _identity(db, code, announced):
    _, name, venue, isin, share, public_by, *sources = IDENTITIES[code]
    require(max(public_by, "2022-12-31") < announced, f"{code} evidence too late")
    rows = db.execute("""SELECT code,name,venue,isin,asset_class,currency,addressable
        FROM listings WHERE market='US' AND (upper(trim(code))=? OR upper(trim(isin))=?)""",
        [code, isin]).fetchall()
    expected = "ETF" if code == "SPY" else "Common Stock"
    require(len(rows) == 1 and rows[0][0] == code and
            rows[0][2:] == (venue, isin, expected, "USD", True) and
            (not name or " ".join((rows[0][1] or "").split()) == name),
            f"{code} missing, changed or ambiguous identity")
    return dict(ticker=code, name=rows[0][1], isin=isin, share_class=share, venue=venue,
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
    prices, warnings = pilot._validated_prices(db, [*symbols, "SPY"], days)
    return dict(days=days, purchase=days[1], sale=days[-1], decision=effective, fee_bp=5,
                evidence=evidence, disclosures=warnings, prices=prices,
                receipts=dict(db.execute("SELECT job,sha256 FROM receipts ORDER BY job").fetchall()),
                additions=pilot.account(prices, symbols, days),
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
