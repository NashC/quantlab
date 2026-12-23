"""Retrospective identity checks for a fixed 2023 addition cohort and SPY.

Only the original, dated notice and identity evidence define entry. Later
SEC covers and the archived directory are audit evidence. Period ends are
not filing dates. No continuing index membership or daily identity inferred.
"""
from datetime import date

from quantlab import pilot_projection, stock_cohort_runner as cohort
from quantlab.calendar import xnys
from quantlab.historian import require
from quantlab.stock_membership_events import membership_events
from quantlab.stock_notices import NOTICES

# Issuer report periods or prospectus dates. Each cover confirms the original
# ticker, security class and exchange. SPY retains the symbol through a renaming.
_COVERS = {
    "FICO": (
        ("2024-09-30", "814547/000162828024045719/fico-20240930.htm"),
        ("2025-12-31", "814547/000081454726000011/fico-20251231.htm")),
    "PANW": (
        ("2024-07-31", "1327567/000132756724000029/panw-20240731.htm"),
        ("2026-01-31", "1327567/000132756726000005/panw-20260131.htm")),
    "ABNB": (
        ("2024-12-31", "1559720/000155972025000010/abnb-20241231.htm"),
        ("2025-12-31", "1559720/000155972026000004/abnb-20251231.htm")),
    "BX": (
        ("2024-12-31", "1393818/000119312525042469/d912273d10k.htm"),
        ("2025-12-31", "1393818/000119312526082531/d48618d10k.htm")),
    "UBER": (
        ("2024-12-31", "1543151/000154315125000008/uber-20241231.htm"),
        ("2025-12-31", "1543151/000154315126000015/uber-20251231.htm")),
    "JBL": (
        ("2024-11-30", "898293/000162828025001058/jbl-20241130.htm"),
        ("2025-11-30", "898293/000162828026001450/jbl-20251130.htm")),
    "BLDR": (
        ("2024-12-31", "1316835/000095017025023953/bldr-20241231.htm"),
        ("2025-12-31", "1316835/000119312526054643/bldr-20251231.htm")),
    "SPY": (
        ("2025-01-27", "884394/000119312525013533/d875286d497.htm"),
        ("2026-01-26", "884394/000119312526022775/d77353d497.htm")),
}

_DIRECTORIES = {
    "active": "e3876a12c9ca1e9841cab5f58a2ede5e643834cc5e2da9398ed4680de31530d2",
    "delisted": "0ce4520dc42c0c4ee25657641c39a15e154cc6c7e99025ae7a5770994f89d653",
}


def _directories(db):
    for kind, digest in _DIRECTORIES.items():
        found = db.execute("""SELECT r.source_rows, count(*), count(distinct l.ordinal),
            min(l.ordinal),max(l.ordinal) FROM receipts r JOIN listings l USING(id)
            WHERE r.job=? AND r.kind=? AND r.market='US' AND r.sha256=?
            AND l.population=? AND l.market='US' AND r.intake_state='STORED'
            GROUP BY r.id, r.source_rows""", [kind + " US", kind, digest, kind]).fetchall()
        require(len(found) == 1, "Missing reviewed " + kind + " directory")
        n = found[0][0]
        require(n and found[0] == (n, n, n, 0, n - 1), "Incomplete " + kind + " directory")


def _entry(code, through):
    effective = cohort.IDENTITIES[code][0]
    notice = NOTICES.get(effective)
    require(notice and notice["verified"] is True and notice["added"].count(code) == 1
            and notice["announced"] < effective
            and notice["source"].startswith("https://press.spglobal.com/" + notice["announced"] + "-"),
            "Unverified addition " + code)
    history = membership_events(through, symbol=code)
    events = history["events"]
    require(len(events) == 1 and events[0]["effective"] == effective
            and events[0]["added"] and events[0]["kind"] == "quarterly",
            "Unexpected membership change " + code)
    return history


def verify(db, codes, days):
    """Check a contiguous session range using a pilot_projection.open_panel connection."""
    days, codes = list(days), list(codes)
    require(codes and all(type(c) is str and c in _COVERS for c in codes)
            and len(set(codes)) == len(codes), "Invalid identity scope")
    require(days and all(type(d) is str and date.fromisoformat(d).isoformat() == d for d in days)
            and "2023-12-29" <= days[0] <= days[-1] <= "2025-12-31", "Invalid identity dates")
    first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    require([s.date().isoformat() for s in xnys(first, last).sessions_in_range(first, last)] == days,
            "Incomplete identity sessions")
    _directories(db)
    result = {}
    for code in codes:
        membership = None if code == "SPY" else _entry(code, days[-1])
        cutoff = membership["events"][0]["announced"] if membership else "2023-12-29"
        identity = cohort._identity(db, code, cutoff)
        require(db.execute("""SELECT count(*) FROM listings l JOIN receipts r USING(id)
            WHERE l.code=? AND l.market='US' AND l.population='active' AND r.job='active US'""",
            [code]).fetchone() == (1,), "Unlinked listing " + code)
        review = dict(
            covers=[dict(report_date=d, source=cohort.SEC + path) for d, path in _COVERS[code]],
            daily_continuity="unverified_between_filings", receipt_lineage=pilot_projection.LINEAGE,
        )
        if code == "BLDR" and days[-1] >= "2025-08-12":
            # Item 5 of the 2025 annual report. Same common stock, not a replacement.
            review["additional_listing"] = dict(venue="NYSE Texas", since="2025-08-12",
                                                source=review["covers"][-1]["source"])
        if code == "PANW" and days[-1] >= "2024-12-16":
            splits = db.execute("""SELECT ex_date::VARCHAR,terms FROM splits JOIN receipts USING(id)
                WHERE market='US' AND code='PANW' AND kind='splits'
                AND ex_date BETWEEN '2023-12-29' AND ?""", [days[-1]]).fetchall()
            require(splits == [("2024-12-16", "2.000000/1.000000")], "PANW split mismatch")
            review["split"] = dict(effective="2024-12-16", ratio="2:1",
                source=cohort.SEC + "1327567/000132756724000040/panw-20241031.htm")
        result[code] = dict(**identity, membership=membership, retrospective_audit=review,
                            continuing_membership_verified=False, research_authorized=False)
    return result
