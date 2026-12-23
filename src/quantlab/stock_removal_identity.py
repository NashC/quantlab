"""Retrospective archive leads for index removals. Never supply these to a selector."""
from collections import Counter, defaultdict
from datetime import date
from quantlab import stock_historical_exits, stock_long_identity, stock_archive_screen
from quantlab.calendar import xnys
from quantlab.historian import require


def _valid_isin(value):
    """ISO 6166 syntax and check digit only. Never evidence of identity."""
    import re
    if not re.fullmatch("[A-Z]{2}[A-Z0-9]{9}[0-9]", value or ""):
        return False
    digits = "".join(str(int(c, 36)) for c in value)
    total = 0
    for i, digit in enumerate(reversed(digits)):
        n = int(digit) * (1 + i % 2)
        total += n if n < 10 else n - 9
    return total % 10 == 0


def _audit(db, removals):
    calendar = xnys(date(2022,12,1), date(2025,12,31))
    codes = sorted({e["symbol"] for e in removals})
    matches = defaultdict(list)
    for code, population, name, isin, venue, category, addressable, uses in db.execute("""
        WITH directory AS (
          SELECT *,count(*) OVER (PARTITION BY upper(trim(isin))) AS uses
          FROM listings WHERE market='US'
        )
        SELECT upper(trim(code)),population,name,isin,venue,asset_class,addressable,uses
        FROM directory WHERE upper(trim(code)) IN (SELECT unnest(?::VARCHAR[]))
        ORDER BY population,ordinal""", [codes]).fetchall():
        matches[code].append(dict(population=population,name=name,isin=isin,venue=venue,
                                  category=category,addressable=addressable,uses=uses))
    marks = {}
    for code, day, n, valid in db.execute("""
        SELECT code,session::VARCHAR,count(*),count(*) FILTER (close_price>0 AND volume>0)
        FROM receipts JOIN prices USING(id) WHERE market='US' AND kind='eod'
        AND code IN (SELECT unnest(?::VARCHAR[])) AND session BETWEEN '2022-12-01' AND '2025-12-31'
        GROUP BY code,session""", [codes]).fetchall():
        marks[code,day] = "duplicate" if n>1 else "observed" if valid else "invalid"
    rows = []
    for event in removals:
        code, day = event["symbol"], event["effective"]
        prior = calendar.previous_session(day).date().isoformat()
        found = matches[code]
        if not found:
            status = "missing_symbol"
        elif len(found)>1:
            status = "ambiguous_symbol"
        else:
            row = found[0]
            if not row["addressable"] or row["category"]!="Common Stock":
                status = "unsupported_listing"
            elif not (row["isin"] or "").strip():
                status = "missing_isin"
            elif row["uses"] != 1:
                status = "shared_isin"
            elif not _valid_isin(row["isin"]):
                status = "invalid_isin"
            else:
                status = "unique_directory_lead"
        rows.append(dict(symbol=code, effective=day, notice=event["source"],
                         filing=event["merger_filing"], exchange=event["exchange_notice"],
                         directory=found, status=status, prior_session=prior,
                         prior_mark=marks.get((code,prior),"missing"),
                         effective_mark=marks.get((code,day),"missing"),
                         dated_security_id=None, bookable=False))
    require(len({(x["symbol"],x["effective"]) for x in rows})==len(rows),"Repeated removal")
    return dict(rows=rows, counts=dict(Counter(x["status"] for x in rows)),
                transition_counts=dict(Counter(x["prior_mark"]+" to "+x["effective_mark"] for x in rows)),
                verified=0, research_authorized=False, retrospective_only=True)


def audit(db):
    """Use a new read transaction on the default projection and its verified prefix."""
    screen = stock_archive_screen
    checkpoint = screen._pin(db, screen.world_quality.read_snapshot(screen.dates.DEFAULT_QUALITY)["report"])
    stock_long_identity._directories(db)
    events = stock_historical_exits.report("2025-12-31")["removals"]
    return dict(checkpoint=checkpoint, **_audit(db, events))


if __name__ == "__main__":
    import json
    screen = stock_archive_screen
    with screen.duckdb.connect(str(screen.dates.DEFAULT_DATABASE), read_only=True,
                               config=screen.clean.CONFIG) as db:
        db.begin()
        print(json.dumps(audit(db), sort_keys=True))
