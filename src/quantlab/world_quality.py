"""Build a read-only quality report for a saved worldwide Historian batch."""

import argparse
import gzip
import hashlib
import json
import os
import sqlite3
import sys
import zlib
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import duckdb
import exchange_calendars

from quantlab import historian as h, world_database as world
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.records import _sync

VERSION = 2
VENUES = ("NYSE", "NYSE ARCA", "NASDAQ", "BATS")
CALENDAR_START = date(1900, 1, 1)
CALENDAR_END = date(2099, 12, 31)
EXAMPLES = 5
DEFAULT_SEED = "quantlab-quality-v1"
REVIEW_GROUPS = (
    ("sessions_and_event_dates", ("calendar_gap", "missing_event_bar")),
    ("adjustments", ("action_adjustment_gap", "unexplained_adjustment")),
    ("large_moves", ("large_adjusted_move",)),
    ("other", ()),
)


class InvalidSnapshot(ValueError):
    """The saved report cannot serve as a comparison baseline."""


class IncompatibleSnapshot(ValueError):
    """The previous report does not describe an earlier checkpoint of this archive."""


DIRECTORY = """
CREATE TEMP TABLE addresses AS
WITH directory AS (
    SELECT market,code,count(*) AS entries,
           CASE WHEN count(*)=1 THEN coalesce(nullif(min(asset_class),''),'unknown')
                ELSE 'ambiguous' END AS asset_class,
           CASE WHEN count(*)=1 THEN min(population) ELSE 'ambiguous' END AS population,
           CASE WHEN count(*)=1 THEN min(venue) END AS venue,
           CASE WHEN count(*)=1 THEN min(id) END AS listing_receipt
    FROM listings WHERE addressable GROUP BY market,code
)
SELECT d.*,coalesce(c.endpoints,0) AS endpoints,
       coalesce(c.screen_status,'UNTOUCHED') AS screen_status
FROM directory d LEFT JOIN coverage c USING(market,code)
"""

# A calendar ordinal lets the gap check scan observed bars without expanding a
# row for every expected date of every instrument.
SESSION_GAPS = """
WITH pairs AS (
    SELECT p.id,p.ordinal,p.session,s.session_number,
           lag(p.session) OVER series AS prior_session,
           lag(s.session_number) OVER series AS prior_number
    FROM prices p JOIN calendar_scope a USING(id)
    JOIN sessions s USING(session)
    WHERE p.id BETWEEN ? AND ?
    WINDOW series AS (PARTITION BY p.id ORDER BY p.session,p.ordinal)
)
SELECT a.market,a.code,p.id,p.ordinal,p.prior_session,p.session,
       missing.session AS first_missing_session,
       p.session_number-p.prior_number-1 AS missing_sessions
FROM pairs p JOIN calendar_scope a USING(id)
JOIN sessions missing ON missing.session_number=p.prior_number+1
WHERE p.session_number>p.prior_number+1
"""

UNMATCHED_ACTIONS = """
SELECT e.market,e.code,e.id,e.ordinal,e.ex_date,e.kind,
       CASE WHEN cs.id IS NULL THEN 'calendar_unknown'
            WHEN s.session IS NULL THEN 'outside_regular_session'
            ELSE 'regular_session_without_bar' END AS timing
FROM in_span_actions e LEFT JOIN calendar_scope cs ON cs.id=e.price_id
LEFT JOIN sessions s ON s.session=e.ex_date
WHERE e.price_id BETWEEN ? AND ? AND NOT EXISTS (
    SELECT 1 FROM prices observed WHERE observed.id BETWEEN ? AND ?
      AND observed.id=e.price_id AND observed.session=e.ex_date
)
"""


def rows(db, sql, parameters=None):
    result = db.execute(sql, parameters)
    columns = [c[0] for c in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def directory_summary(db, pending):
    return dict(
        pending_directory_jobs=pending,
        received_directory_jobs=db.execute(
            "SELECT count(*) FROM receipts WHERE code IS NULL").fetchone()[0],
        unsupported_entries=rows(db, """
            SELECT market,population,count(*) AS entries FROM listings WHERE NOT addressable
            GROUP BY ALL ORDER BY ALL"""),
        coverage=rows(db, """
            SELECT market,asset_class,population,count(*) AS addresses,
                   countif(entries>1) AS identity_collisions,
                   countif(endpoints=0) AS untouched,countif(endpoints BETWEEN 1 AND 2) AS partial,
                   countif(endpoints=3) AS complete,countif(screen_status='BLOCK') AS blocked,
                   countif(screen_status='REVIEW') AS review,countif(screen_status='SCREENED') AS screened,
                   sum(3-endpoints)::BIGINT AS pending_endpoints
            FROM addresses GROUP BY ALL ORDER BY market,asset_class,population"""),
        endpoints=rows(db, """
            WITH expected AS (
                SELECT market,code,asset_class,population,endpoint.kind
                FROM addresses CROSS JOIN (VALUES ('eod'),('div'),('splits')) AS endpoint(kind)
            ), rejected AS (SELECT id,count(*) AS n FROM rejects GROUP BY id)
            SELECT e.market,e.asset_class,e.population,e.kind,count(*) AS expected,
                   countif(r.id IS NULL) AS pending,count(*) FILTER (WHERE r.source_rows=0) AS saved_empty,
                   count(*) FILTER (WHERE r.source_rows>0) AS saved_nonempty,
                   coalesce(sum(j.n),0)::BIGINT AS rejected_rows
            FROM expected e LEFT JOIN receipts r USING(market,code,kind)
            LEFT JOIN rejected j USING(id)
            GROUP BY ALL ORDER BY e.market,e.asset_class,e.population,e.kind"""),
    )


def screen_findings(db):
    groups = rows(db, """
        SELECT f.market,a.asset_class,a.population,a.screen_status,f.severity,f.kind,f.reason,
               count(DISTINCT f.code) AS addresses,sum(f.occurrences)::BIGINT AS occurrences,
               first(f.code ORDER BY f.code,f.detail) AS example_code,
               first(f.detail ORDER BY f.code,f.detail) AS example_detail,
               first(coalesce(r.id,a.listing_receipt) ORDER BY f.code,f.detail) AS example_receipt
        FROM findings f JOIN addresses a USING(market,code)
        LEFT JOIN receipts r USING(market,code,kind)
        GROUP BY ALL ORDER BY f.market,a.asset_class,a.population,a.screen_status,f.severity,f.kind,f.reason""")
    ranking = {reason: name for name, reasons in REVIEW_GROUPS for reason in reasons}
    matches = {name: set() for name, _ in REVIEW_GROUPS}
    for market, code, reason in db.execute("""
        SELECT DISTINCT f.market,f.code,f.reason FROM findings f JOIN addresses a USING(market,code)
        WHERE a.screen_status='REVIEW' AND f.severity='REVIEW'""").fetchall():
        matches[ranking.get(reason, "other")].add((market, code))
    covered = set()
    priorities = []
    for name, addresses in matches.items():
        priorities.append(dict(check=name, matching=len(addresses), newly_covered=len(addresses - covered)))
        covered.update(addresses)
    return groups, priorities


def all_zero_price_bars(db, prior_count):
    """Report the same exact exclusions as the cleaned price view."""
    # Intake flags every exact all-zero bar as price_range. Use receipt metadata
    # to restrict the scan without changing the normalized or raw source rows.
    db.execute(f"""
        CREATE TEMP TABLE all_zero_bars AS
        SELECT p.id,p.ordinal,p.session,r.market,r.code
        FROM prices p JOIN receipts r USING(id)
        WHERE json_extract(r.issues,'$.price_range')::BIGINT>0 AND ({world.ALL_ZERO_BAR}) IS TRUE
    """)
    count, addresses, added = db.execute("""
        SELECT count(*),count(DISTINCT (market,code)),count(*) FILTER (WHERE id>?) FROM all_zero_bars
    """, [prior_count]).fetchone()
    missing, dividends, splits = db.execute(f"""
        WITH missing_dates AS (
            SELECT DISTINCT z.id,z.market,z.code,z.session FROM all_zero_bars z
            WHERE NOT EXISTS (
                SELECT 1 FROM prices p WHERE p.id=z.id AND p.session=z.session
                  AND ({world.ALL_ZERO_BAR}) IS NOT TRUE
            )
        ), affected_actions AS (
            SELECT r.kind,e.id,e.ex_date FROM distributions e JOIN receipts r USING(id)
            UNION ALL
            SELECT r.kind,e.id,e.ex_date FROM splits e JOIN receipts r USING(id)
        )
        SELECT (SELECT count(*) FROM missing_dates),
               count(*) FILTER (WHERE a.kind='div'),count(*) FILTER (WHERE a.kind='splits')
        FROM missing_dates d JOIN receipts r USING(market,code)
        JOIN affected_actions a ON a.id=r.id AND a.ex_date=d.session
    """).fetchone()
    return dict(rule_version=world.ALL_ZERO_BAR_RULE_VERSION, price_rows=count, addresses=addresses,
                dates_left_missing=missing, new_price_rows=added if prior_count is not None else None,
                actions_on_missing_dates=dict(dividends=dividends, splits=splits),
                groups=rows(db, """
                    SELECT z.market,a.asset_class,a.population,count(*) AS price_rows,
                           count(DISTINCT z.code) AS addresses
                    FROM all_zero_bars z JOIN addresses a USING(market,code)
                    GROUP BY ALL ORDER BY ALL
                """), examples=rows(db, """
                    SELECT market,code,id AS receipt,ordinal,session FROM all_zero_bars
                    ORDER BY (id>?) DESC NULLS LAST,id,ordinal LIMIT ?
                """, [prior_count, EXAMPLES]))


def session_tables(db, *, scoped=False):
    """Prepare diagnostics for the addresses relation, restricting large scans when scoped."""
    price_scope = "JOIN receipts r USING(id) JOIN addresses a USING(market,code)" if scoped else ""
    db.execute(f"""
        CREATE TEMP TABLE price_spans AS
        SELECT p.id,min(session) AS first_session,max(session) AS last_session
        FROM prices p {price_scope} GROUP BY p.id""")
    db.execute("""
        CREATE TEMP TABLE calendar_inputs AS
        SELECT r.id,a.market,a.code,p.first_session,p.last_session,
               CASE WHEN r.id IS NULL THEN 'price_pending'
                    WHEN a.entries>1 THEN 'ambiguous_listing'
                    WHEN p.id IS NULL THEN 'no_normalized_prices'
                    WHEN f.code IS NOT NULL THEN 'blocked_prices'
                    WHEN a.market!='US' OR a.venue IS NULL OR a.venue NOT IN (SELECT unnest(?))
                      OR a.asset_class NOT IN ('ETF','Common Stock') THEN 'unsupported_calendar'
                    WHEN p.first_session<? OR p.last_session>? THEN 'outside_supported_dates'
               END AS unknown_reason
        FROM addresses a
        LEFT JOIN receipts r ON r.market=a.market AND r.code=a.code AND r.kind='eod'
        LEFT JOIN price_spans p USING(id)
        LEFT JOIN (SELECT DISTINCT market,code FROM findings WHERE kind='eod' AND severity='BLOCK') f
          ON f.market=a.market AND f.code=a.code
        WHERE a.endpoints>0
    """, [list(VENUES), CALENDAR_START, CALENDAR_END])
    db.execute("""
        CREATE TEMP VIEW calendar_scope AS
        SELECT id,market,code,first_session,last_session FROM calendar_inputs WHERE unknown_reason IS NULL
    """)
    first, last = db.execute("SELECT min(first_session),max(last_session) FROM calendar_scope").fetchone()
    db.execute("CREATE TEMP TABLE sessions(session DATE,session_number INTEGER)")
    if first is not None:
        schedule = xnys(first, last).sessions_in_range(first, last).to_frame(name="session")
        schedule["session_number"] = range(len(schedule))
        db.register("regular_sessions", schedule.reset_index(drop=True))
        db.execute("INSERT INTO sessions SELECT session,session_number FROM regular_sessions")
        db.unregister("regular_sessions")
    db.execute("""
        CREATE TEMP TABLE gaps(market VARCHAR,code VARCHAR,id BIGINT,ordinal INTEGER,
                               prior_session DATE,session DATE,first_missing_session DATE,missing_sessions INTEGER)
    """)
    db.execute("""
        CREATE TEMP TABLE unmatched_actions(market VARCHAR,code VARCHAR,id BIGINT,ordinal INTEGER,
                                            ex_date DATE,kind VARCHAR,timing VARCHAR)
    """)
    action_scope = "JOIN addresses a USING(market,code)" if scoped else ""
    db.execute(f"""
        CREATE TEMP TABLE dated_actions AS
        WITH events AS (
            SELECT id,ordinal,ex_date FROM distributions
            UNION ALL
            SELECT id,ordinal,ex_date FROM splits
        )
        SELECT p.id AS price_id,r.market,r.code,e.*,r.kind,
               CASE WHEN p.id IS NULL THEN 'price_pending'
                    WHEN b.id IS NULL THEN 'no_normalized_prices'
                    WHEN e.ex_date<b.first_session OR e.ex_date>b.last_session THEN 'outside_price_span'
                    ELSE 'inside_price_span' END AS coverage
        FROM events e JOIN receipts r USING(id) {action_scope}
        LEFT JOIN receipts p ON p.market=r.market AND p.code=r.code AND p.kind='eod'
        LEFT JOIN price_spans b ON b.id=p.id
        ORDER BY p.id
    """)
    db.execute("""
        CREATE TEMP VIEW in_span_actions AS SELECT * FROM dated_actions WHERE coverage='inside_price_span'
    """)
    # Bound joins and date windows by price receipts. An action can arrive in
    # another batch, so match it by address before checking its price receipt.
    partitions = db.execute("""
        WITH spans AS (SELECT id,(row_number() OVER (ORDER BY id)-1)//512 AS batch FROM price_spans)
        SELECT min(id),max(id) FROM spans GROUP BY batch ORDER BY batch
    """).fetchall()
    for low, high in partitions:
        db.execute("INSERT INTO gaps " + SESSION_GAPS, [low, high])
        db.execute("INSERT INTO unmatched_actions " + UNMATCHED_ACTIONS, [low, high, low, high])
    db.execute("""
        CREATE TEMP TABLE calendar_bars AS
        SELECT p.id,count(s.session) AS regular,count(*)-count(s.session) AS outside
        FROM prices p JOIN calendar_scope USING(id) LEFT JOIN sessions s USING(session)
        GROUP BY p.id
    """)


def session_diagnostics(db):
    session_tables(db)
    return dict(
        session_coverage=rows(db, """
            WITH missing AS (
                SELECT id,sum(missing_sessions)::BIGINT AS n,
                       countif(missing_sessions=1) AS single_session_gaps FROM gaps GROUP BY id
            )
            SELECT a.market,a.asset_class,a.population,a.screen_status,count(*) AS started,
                   count(b.id) AS calendar_mapped,
                   count(*) FILTER (WHERE b.regular>=2) AS tested,
                   count(*) FILTER (WHERE b.id IS NULL OR b.regular<2) AS unknown,
                   count(m.n) AS addresses_with_session_gaps,
                   coalesce(sum(m.single_session_gaps),0)::BIGINT AS single_session_gaps,
                   coalesce(sum(m.n),0)::BIGINT AS missing_sessions_between_regular_bars,
                   count(*) FILTER (WHERE b.outside>0) AS addresses_with_off_calendar_bars,
                   coalesce(sum(b.outside),0)::BIGINT AS off_calendar_bars
            FROM addresses a JOIN calendar_inputs c USING(market,code)
            LEFT JOIN calendar_bars b USING(id) LEFT JOIN missing m USING(id)
            GROUP BY ALL ORDER BY a.market,a.asset_class,a.population,a.screen_status"""),
        unknown_session_coverage=rows(db, """
            SELECT c.market,a.asset_class,a.population,a.screen_status,
                   coalesce(c.unknown_reason,'fewer_than_two_regular_bars') AS reason,
                   count(*) AS addresses
            FROM calendar_inputs c JOIN addresses a USING(market,code) LEFT JOIN calendar_bars b USING(id)
            WHERE c.unknown_reason IS NOT NULL OR b.regular<2
            GROUP BY ALL ORDER BY c.market,a.asset_class,a.population,a.screen_status,reason"""),
        gap_examples=rows(db, """
            SELECT g.*,r.sha256 FROM gaps g JOIN receipts r USING(id)
            QUALIFY row_number() OVER (PARTITION BY g.missing_sessions=1
                ORDER BY g.missing_sessions DESC,g.market,g.code,g.session,g.ordinal)<=?
            ORDER BY g.missing_sessions,g.market,g.code,g.session,g.ordinal""", [EXAMPLES]),
        action_coverage=rows(db, """
            WITH counts AS (
                SELECT market,code,kind,count(*) AS normalized_events,
                       countif(coverage='price_pending') AS price_pending,
                       countif(coverage='no_normalized_prices') AS no_normalized_prices,
                       countif(coverage='outside_price_span') AS outside_price_span,
                       countif(coverage='inside_price_span') AS inside_price_span
                FROM dated_actions GROUP BY ALL
            ), unmatched AS (
                SELECT market,code,kind,count(*) AS n FROM unmatched_actions GROUP BY ALL
            )
            SELECT c.market,a.asset_class,a.population,c.kind,
                   sum(c.normalized_events)::BIGINT AS normalized_events,
                   sum(c.price_pending)::BIGINT AS price_pending,
                   sum(c.no_normalized_prices)::BIGINT AS no_normalized_prices,
                   sum(c.outside_price_span)::BIGINT AS outside_price_span,
                   sum(c.inside_price_span-coalesce(u.n,0))::BIGINT AS matched_price_date,
                   coalesce(sum(u.n),0)::BIGINT AS unmatched_price_date
            FROM counts c JOIN addresses a USING(market,code)
            LEFT JOIN unmatched u USING(market,code,kind)
            GROUP BY ALL ORDER BY c.market,a.asset_class,a.population,c.kind"""),
        unmatched_actions=rows(db, """
            SELECT e.market,a.asset_class,a.population,e.kind,e.timing,
                   count(DISTINCT e.code) AS addresses,count(*) AS events,
                   countif(isodow(e.ex_date)>5) AS weekend_events
            FROM unmatched_actions e JOIN addresses a USING(market,code)
            GROUP BY ALL ORDER BY e.market,a.asset_class,a.population,e.kind,e.timing"""),
        action_examples=rows(db, """
            SELECT e.*,r.sha256 FROM unmatched_actions e JOIN receipts r USING(id)
            QUALIFY row_number() OVER (PARTITION BY timing ORDER BY e.market,e.code,e.ex_date,e.id,e.ordinal)<=?
            ORDER BY e.timing,e.market,e.code,e.ex_date,e.id,e.ordinal""", [EXAMPLES]),
    )


def audit_sample(db, seed):
    return rows(db, """
        WITH selected AS (
            SELECT a.market,a.code,a.asset_class,a.population,a.screen_status,
                   count(*) OVER strata AS population_size,
                   r.id AS price_receipt,r.sha256,r.source_rows
            FROM addresses a JOIN receipts r ON r.market=a.market AND r.code=a.code AND r.kind='eod'
            WHERE a.population IN ('active','delisted') AND a.screen_status IN ('SCREENED','REVIEW')
            WINDOW strata AS (PARTITION BY a.population,a.screen_status)
            QUALIFY row_number() OVER (strata ORDER BY sha256(to_json([?,a.market,a.code])),a.market,a.code)<=3
        )
        SELECT s.* EXCLUDE (source_rows),p.session AS example_session,p.ordinal AS price_ordinal
        FROM selected s LEFT JOIN prices p ON p.id=s.price_receipt AND p.ordinal=s.source_rows//2
        ORDER BY s.population,s.screen_status,s.market,s.code""", [seed])


def address_index(db):
    # Only started histories enter the comparison. Hash a stable multiset of
    # findings so a warning change with the same status still appears in the delta.
    return db.execute("""
        WITH signatures AS (
            SELECT market,code,sha256(to_json(list([severity,kind,reason,occurrences::VARCHAR,detail]
                       ORDER BY severity,kind,reason,occurrences,detail))) AS findings
            FROM findings GROUP BY market,code
        )
        SELECT a.market,a.code,a.endpoints,a.screen_status,s.findings
        FROM addresses a LEFT JOIN signatures s USING(market,code)
        WHERE a.endpoints>0 ORDER BY a.market,a.code""").fetchall()


def receipt_lineage(db, prior_count=None, *, through=None):
    """Hash ordered receipt metadata without opening the archived payloads."""
    fingerprint = hashlib.sha256()
    prior_digest = fingerprint.hexdigest() if prior_count == 0 else None
    predicate = "WHERE id<=?" if through is not None else ""
    result = db.execute(f"""
        SELECT id,job,sha256,source_rows,intake_state,issues,reserved,received
        FROM receipts {predicate} ORDER BY id
    """, [through] if through is not None else [])
    while page := result.fetchmany(4096):
        for receipt in page:
            fingerprint.update(json_bytes(receipt))
            if receipt[0] == prior_count:
                prior_digest = fingerprint.hexdigest()
    return fingerprint.hexdigest(), prior_digest


def compare(previous, checkpoint, index, prior_digest):
    if previous is None:
        return None
    prior = previous["report"]["checkpoint"]
    compatible = ("vintage", "schema", "screen_version")
    if previous["report"]["report_version"] != VERSION or any(prior[k] != checkpoint[k] for k in compatible):
        raise IncompatibleSnapshot("Previous quality snapshot uses another vintage or version")
    if prior["responses"] > checkpoint["responses"]:
        raise IncompatibleSnapshot("Previous quality snapshot is newer")
    if prior["receipt_lineage_sha256"] != prior_digest:
        raise IncompatibleSnapshot("Previous snapshot and current projection have different receipt histories")
    if prior["projection_key"] == checkpoint["projection_key"]:
        return previous["report"]["changes"]
    if prior["responses"] == checkpoint["responses"]:
        raise IncompatibleSnapshot("Projection changed without new receipts")
    old = {(m, c): (n, s, f) for m, c, n, s, f in previous["index"]}
    counts = Counter()
    examples = {}
    for market, code, endpoints, status, findings in index:
        before = old.pop((market, code), None)
        reasons = ["newly_started"] if before is None else [
            name for name, left, right in zip(("endpoints_changed", "status_changed", "findings_changed"),
                                              before, (endpoints, status, findings), strict=True) if left != right
        ]
        for reason in reasons:
            counts[reason] += 1
            sample = examples.setdefault(reason, [])
            if len(sample) < EXAMPLES:
                sample.append(dict(market=market, code=code, before=before and before[:2],
                                   after=(endpoints, status)))
    if old:
        raise IncompatibleSnapshot("Previously started addresses disappeared")
    return dict(from_checkpoint=prior, counts=dict(counts), examples=examples)


def source_state(db, source, responses):
    # Take a short SQLite snapshot so the count, catalogue and anchor receipts
    # come from the same commit even while the collector appends.
    with closing(h.connection(source.absolute())) as archive:
        archive.execute("BEGIN")
        source_count = archive.execute("SELECT coalesce(max(rowid),0) FROM responses").fetchone()[0]
        h.require(source_count >= responses, "Source is behind the projection")
        directories = {job for (job,) in db.execute("SELECT job FROM receipts WHERE code IS NULL").fetchall()}
        for receipt in db.execute("""
            SELECT id,job,sha256,source_rows,intake_state,issues,reserved,received
            FROM receipts WHERE id=? OR job='exchanges' ORDER BY id""", [responses]).fetchall():
            original = archive.execute("""
                SELECT rowid,job,sha256,rows,state,issues,reserved,received FROM responses WHERE rowid=?
            """, [receipt[0]]).fetchone()
            h.require(receipt == original, "Source receipt does not match the projection. Use the matching archive")
        expected = h.catalog(archive) if "exchanges" in directories else ["exchanges"]
    return source_count-responses, sorted(set(expected) - directories)


def build(database, source, *, proof=None, seed=DEFAULT_SEED, previous=None, reuse=False):
    """Read one committed projection. The proof must name the same replayed checkpoint."""
    config = {"threads": 2, "memory_limit": "1GB", "max_temp_directory_size": "0MB"}
    with duckdb.connect(str(database), read_only=True, config=config) as db:
        db.begin()
        world.check_schema(db)
        (saved,) = db.execute("SELECT * FROM checkpoint").fetchall()
        vintage, schema, screen_version, responses, source_hash, table_checks = saved
        h.require((schema, screen_version) == (world.SCHEMA, world.SCREEN_VERSION), "Unsupported projection version")
        h.require(source.stem == vintage, "Source and projection vintages differ")
        h.require(world.table_checks(db) == table_checks, "Projection table checks failed")
        key = world._projection_key(saved)
        checkpoint = dict(vintage=vintage, schema=schema, screen_version=screen_version,
                          responses=responses, source_sha256=source_hash, projection_key=key)
        proof_matches = bool(proof and proof.get("verified") is True and proof.get("projection_key") == key)
        lag, pending_directories = source_state(db, source, responses)
        state = dict(
            projection_verified=proof_matches, projection_lag_receipts=lag,
            database_state="unverified" if not proof_matches else "partial" if lag else "caught_up",
            proof_state=("matched" if proof_matches else proof.get("proof_state", "checkpoint_mismatch")
                         if proof else "missing"),
        )
        prior_report = previous["report"] if previous else None
        if (reuse and prior_report and prior_report["report_version"] == VERSION
                and prior_report["checkpoint"]["projection_key"] == key
                and prior_report["calendar"]["library_version"] == exchange_calendars.__version__
                and prior_report.get("all_zero_price_bars", {}).get("rule_version") == world.ALL_ZERO_BAR_RULE_VERSION
                and "actions_on_missing_dates" in prior_report["all_zero_price_bars"]
                and prior_report["audit_sample"]["seed"] == seed):
            return dict(prior_report, **state), previous["index"]

        prior_count = prior_report["checkpoint"]["responses"] if prior_report else None
        checkpoint["receipt_lineage_sha256"], prior_digest = receipt_lineage(db, prior_count)
        db.execute(DIRECTORY)
        h.require(not db.execute("SELECT 1 FROM coverage ANTI JOIN addresses USING(market,code) LIMIT 1").fetchone(),
                  "Saved history lacks an addressable listing")
        directory = directory_summary(db, pending_directories)
        findings, priorities = screen_findings(db)
        zero_bars = all_zero_price_bars(db, prior_count)
        diagnostics = session_diagnostics(db)
        index = address_index(db)
        changes = compare(previous, checkpoint, index, prior_digest)
        report = dict(
            report_version=VERSION, checkpoint=checkpoint, research_authorized=False,
            **state,
            calendar=dict(library_version=exchange_calendars.__version__, schedule="XNYS regular sessions",
                          mapped_us_venues=VENUES, first_supported=CALENDAR_START, last_supported=CALENDAR_END,
                          window="observed price span with unknown listing boundaries"),
            directory=directory, screen_findings=findings, review_priorities=priorities,
            diagnostics=diagnostics, all_zero_price_bars=zero_bars,
            audit_sample=dict(seed=seed, addresses=audit_sample(db, seed)), changes=changes,
        )
    return report, index


def read_snapshot(path):
    h.require(not path.is_symlink() and path.is_file() and path.stat().st_mode & 0o077 == 0,
              "Use a private quality snapshot")
    content = path.read_bytes()
    try:
        envelope = json.loads(gzip.decompress(content))
        body = envelope["body"]
        h.require(digest(json_bytes(body)) == envelope["sha256"], "Quality snapshot checksum mismatch")
        h.require(isinstance(body["report"], dict) and type(body["report"]["report_version"]) is int
                  and isinstance(body["index"], list), "Invalid quality snapshot structure")
    except (gzip.BadGzipFile, EOFError, ValueError, KeyError, TypeError, zlib.error) as exc:
        raise InvalidSnapshot(f"Invalid quality snapshot ({exc})") from exc
    return body


def write_snapshot(path, report, index, *, replace=False):
    h.require(not path.is_symlink(), "Unexpected quality snapshot link")
    body = dict(report=report, index=index)
    payload = json_bytes(dict(body=body, sha256=digest(json_bytes(body))))
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(gzip.compress(payload, compresslevel=3, mtime=0))
            out.flush()
            os.fsync(out.fileno())
            if replace:
                os.replace(temp, path)
            else:
                os.link(temp, path)
            _sync(path.parent)
        finally:
            if temp.exists():
                temp.unlink()


def maintenance_proof(path):
    from quantlab import world_monitor

    status = h._json(path.read_bytes())
    h.require(status.get("verification_digest") == world_monitor._seal(status), "Invalid maintenance status checksum")
    finished = datetime.fromisoformat(status["finished"])
    if status.get("stage") == "complete" and timedelta(0) <= h.now()-finished < timedelta(minutes=100):
        return status["database"]
    return dict(proof_state="stale" if status.get("stage") == "complete" else "maintenance_incomplete")


def markdown(report):
    checkpoint = report["checkpoint"]
    coverage = report["directory"]["coverage"]
    tested = report["diagnostics"]["session_coverage"]
    lines = [
        "# Worldwide batch quality",
        "",
        f"Vintage {checkpoint['vintage']} · {checkpoint['responses']:,} saved responses · "
        f"{report['database_state'].replace('_', ' ')} · {report['projection_lag_receipts']:,} receipts pending import",
        "",
        f"Projection digest `{checkpoint['source_sha256']}`",
        "",
        "| Acquisition coverage | Addresses |",
        "|---|---:|",
    ]
    for key in ("untouched", "partial", "complete", "screened", "review", "blocked", "identity_collisions"):
        lines.append(f"| {key.replace('_', ' ').title()} | {sum(row[key] for row in coverage):,} |")
    lines.extend([
        "",
        f"Known pending history endpoints **{sum(row['pending_endpoints'] for row in coverage):,}**. "
        f"Pending directory jobs **{len(report['directory']['pending_directory_jobs']):,}**.",
        "",
        "| Review priority | Matching | Additional addresses |",
        "|---|---:|---:|",
    ])
    for row in report["review_priorities"]:
        lines.append(f"| {row['check'].replace('_', ' ').title()} | {row['matching']:,} | {row['newly_covered']:,} |")
    zero_bars = report.get("all_zero_price_bars")
    if zero_bars is not None:
        lines.extend(["", f"The cleaned price view excludes **{zero_bars['price_rows']:,}** all-zero bars "
                      f"across **{zero_bars['addresses']:,}** addresses, leaving "
                      f"**{zero_bars['dates_left_missing']:,}** price dates missing."])
        actions = zero_bars.get("actions_on_missing_dates", {})
        if any(actions.values()):
            lines.append(f"The source retains **{actions['dividends']:,} dividends** and "
                         f"**{actions['splits']:,} splits** on those dates.")
    lines.extend(["", "| Calendar diagnostic | Addresses |", "|---|---:|"])
    for key in ("tested", "unknown", "addresses_with_session_gaps", "addresses_with_off_calendar_bars"):
        lines.append(f"| {key.replace('_', ' ').title()} | {sum(row[key] for row in tested):,} |")
    unknown = Counter()
    for row in report["diagnostics"].get("unknown_session_coverage", []):
        unknown[row["reason"]] += row["addresses"]
    if unknown:
        lines.extend(["", "| Reason coverage is unknown | Addresses |", "|---|---:|"])
        lines.extend(f"| {key.replace('_', ' ').capitalize()} | {count:,} |"
                     for key, count in sorted(unknown.items(), key=lambda item: (-item[1], item[0])))
    actions = report["diagnostics"].get("action_coverage")
    if actions is not None:
        lines.extend(["", "| Action-date coverage | Events |", "|---|---:|"])
        action_labels = (
            ("matched_price_date", "Matching price date"),
            ("unmatched_price_date", "Missing price date within span"),
            ("outside_price_span", "Outside price span"),
            ("price_pending", "Price response pending"),
            ("no_normalized_prices", "No normalized prices"),
        )
        lines.extend(f"| {label} | {sum(row[key] for row in actions):,} |" for key, label in action_labels)
    lines.extend(["", "Calendar diagnostics use the observed price span. Listing boundaries and historical venue changes remain unknown.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vintage", nargs="?", type=date.fromisoformat)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--maintenance-status", type=Path, default=world.DEFAULT / "maintenance/status.json")
    parser.add_argument("--verify", action="store_true", help="Replay the projection before reporting")
    parser.add_argument("--previous", type=Path, help="Compare with a saved quality snapshot")
    parser.add_argument("--snapshot", type=Path, help="Save a private comparison snapshot")
    parser.add_argument("--read-snapshot", type=Path, help="Print a previously saved report without opening a database")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--seed", default=DEFAULT_SEED)
    args = parser.parse_args()
    if args.read_snapshot is not None:
        if args.vintage or args.database or args.source or args.verify or args.previous or args.snapshot:
            parser.error("--read-snapshot cannot be combined with report generation options")
        try:
            report = read_snapshot(args.read_snapshot)["report"]
        except (OSError, ValueError, KeyError) as exc:
            parser.exit(1, f"Could not read the batch quality snapshot ({exc})\n")
        print(markdown(report) if args.format == "markdown" else json.dumps(report, indent=2))
        return 0 if report["database_state"] == "caught_up" else 2
    if args.vintage is None:
        parser.error("a vintage or --read-snapshot is required")
    database = args.database or world.DEFAULT / f"world-{args.vintage}-v{world.SCHEMA}.duckdb"
    source = args.source or h.ROOT / f"{args.vintage}.sqlite"
    try:
        if args.snapshot is not None:
            h.require(args.snapshot.name.endswith(".json.gz"), "Use a .json.gz snapshot path")
            h.require(not args.snapshot.exists(), "Snapshot already exists; choose a new path")
        if args.verify:
            proof = world.refresh(source, database, verify=True)
        elif args.maintenance_status.is_file():
            proof = maintenance_proof(args.maintenance_status)
        else:
            proof = None
        previous = read_snapshot(args.previous) if args.previous else None
        report, index = build(database, source, proof=proof, seed=args.seed, previous=previous)
        h.require(report["checkpoint"]["vintage"] == str(args.vintage), "Requested vintage differs from projection")
        if args.snapshot is not None and report["projection_verified"]:
            write_snapshot(args.snapshot, report, index)
    except (OSError, ValueError, KeyError, duckdb.Error, sqlite3.Error) as exc:
        print(f"Could not generate the batch quality report ({exc})", file=sys.stderr)
        return 1
    print(markdown(report) if args.format == "markdown" else json.dumps(json.loads(json_bytes(report)), indent=2))
    return 0 if report["database_state"] == "caught_up" else 2


if __name__ == "__main__":
    raise SystemExit(main())
