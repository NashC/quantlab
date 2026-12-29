"""Fixed retrospective stock sample for exploratory testing only.

Call build in the transaction opened for stock_archive_screen._pin, after
_prepare and stock_archive_actions.classify. Never substitute a surviving name
if any selected record fails validation.
"""
from decimal import Context, localcontext
import re

from quantlab import pilot_projection, stock_archive_screen, world_quality
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

SIZE = 100
POLICY = "stock-universe-pilot-v1"


def _rank(code, isin):
    return digest(f"{POLICY}\n{code}\n{isin}\n".encode("ascii"))


def _sample(db):
    # Only the frozen identity and action screen enter ranking, never outcomes.
    rows = db.execute("""SELECT s.code, d.isin, d.venue, d.population,
                 r.action_state, (r.dividends=0 AND r.splits=0 AND r.receipt_errors=0
                   AND r.missing_terms=0 AND r."overlaps"=0 AND r.unexplained=0
                   AND r.missing_marks=0 AND len(r.action_reasons)=0) AS clear
             FROM stock_scope s LEFT JOIN stock_directory d USING(code)
             FULL JOIN stock_action_review r USING(code)""").fetchall()
    require(len(rows) == len({row[0] for row in rows}) and all(
        code and isin and venue and pop in ("active", "delisted")
        and state in ("NO_ACTIONS", "REVIEW_TERMS", "UNRESOLVED")
        and (state != "NO_ACTIONS" or clear is True)
        for code, isin, venue, pop, state, clear in rows), "Inconsistent stock screen")
    no_actions = [row for row in rows if row[4] == "NO_ACTIONS"]
    eligible = sorted((_rank(code, isin), code, isin, venue, pop)
                      for code, isin, venue, pop, *_ in no_actions if code.upper() != "SPY")
    require(len(eligible) >= SIZE, "Fewer than 100 eligible stocks")
    evidence = {code: dict(isin=isin, venue=venue, population=pop, rank_sha256=rank)
                for rank, code, isin, venue, pop in eligible[:SIZE]}
    active = sum(row["population"] == "active" for row in evidence.values())
    return evidence, dict(preliminary=len(rows), no_actions=len(no_actions), eligible=len(eligible),
                          selected=SIZE, selected_active=active, selected_delisted=SIZE-active)


def build(db, days):
    """Return exact raw closes and dollar volumes through the final fixed session."""
    require(days == stock_archive_screen.sessions(), "Unexpected pilot calendar")
    lineage, _ = world_quality.receipt_lineage(db)
    require(lineage == pilot_projection.LINEAGE, "Pilot requires the pinned receipt history")
    evidence, counts = _sample(db)
    members = list(evidence)
    jobs = {"active US", "delisted US"} | {
        f"{kind} US {code}" for kind in ("eod", "div", "splits") for code in members}
    deliveries = db.execute("""SELECT job,sha256 FROM receipts
        WHERE job IN (SELECT unnest(?::VARCHAR[]))""", [sorted(jobs)]).fetchall()
    require(len(deliveries) == len(jobs), "Ambiguous pilot receipts")
    receipts = dict(deliveries)
    inconsistent = db.execute("""SELECT code FROM receipts LEFT JOIN prices USING(id)
        WHERE market='US' AND kind='eod' AND code IN (SELECT unnest(?::VARCHAR[]))
        GROUP BY code,source_rows,issues
        HAVING count(session)<>source_rows OR count(prices.id)<>source_rows
        OR count(*) FILTER (volume=0)<>coalesce(try_cast(json_extract(issues,'$.zero_volume') AS BIGINT),0)
        LIMIT 1""", [members]).fetchone()
    require(not inconsistent, "Incomplete or inconsistent full price delivery")
    require(receipts.keys() == jobs and all(re.fullmatch("[0-9a-f]{64}", h or "")
                                             for h in receipts.values()), "Incomplete pilot receipts")
    # This pilot deliberately samples zero-action listings. Confirm the complete
    # split response, including events beyond the selected trading window.
    empty = db.execute("""select count(*) from receipts where market='US' and kind='splits'
                        and code in (select unnest(?)) and source_rows=0""", [members]).fetchone()[0]
    require(empty == len(members), "Stock pilot requires verified empty split schedules")
    prices = {code: [] for code in members}
    dollars = {code: [] for code in members}
    bars = db.execute("""SELECT code, session::VARCHAR, close_price, volume, valid
        FROM stock_bars WHERE code IN (SELECT unnest(?::VARCHAR[])) ORDER BY code, session""",
        [members]).fetchall()
    # DuckDB DECIMAL(38,16) times DECIMAL(38,16) has up to 76 significant digits.
    with localcontext(Context(prec=76)):
        for code, day, close, volume, valid in bars:
            i = len(prices[code])
            require(i < len(days) and day == days[i] and valid is True and close and close > 0
                    and volume and volume > 0, f"Invalid pilot session for {code}")
            prices[code].append(format(close, "f"))
            dollars[code].append(format(close * volume, "f"))
    for code, row in evidence.items():
        require(len(prices[code]) == len(days), f"Incomplete pilot history for {code}")
        keys = [row["population"] + " US", "eod US "+code, "div US "+code, "splits US "+code]
        row.update(receipts={k: receipts[k] for k in keys},
                   path_sha256=digest(json_bytes([code, days, prices[code], dollars[code]])))
    return dict(policy=POLICY, members=members, days=days, prices=prices, dollars=dollars,
                evidence=evidence, counts=counts, lineage=lineage, research_authorized=False,
                limitations=[
                    "Retrospective sample conditioned on complete prices and no reported actions over the full window.",
                    "Directory labels do not establish historical identity, membership or exit proceeds.",
                    "Single-provider action coverage is not independent verification. No general population inference.",
                ])
