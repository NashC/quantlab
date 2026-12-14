"""Preview dated US fund trading exclusions and flag other histories for review."""

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import duckdb

from quantlab import historian, world_database, world_quality
from quantlab.codec import digest, json_bytes
from quantlab.records import record
from quantlab.world_quality import rows

RULE_VERSION = 1
BATCH_VERSION = 2
PUBLISHED_VERSION = 1
VINTAGE = "2026-12-13"
SOURCE_SHA256 = "b9eda460490b86b77271bb365c51bfbf6f1c273e17cc4120c98a5007c73251cf"
DEFAULT_DATABASE = world_database.DEFAULT / f"world-{VINTAGE}-v{world_database.SCHEMA}.duckdb"
DEFAULT_QUALITY = world_database.DEFAULT / "maintenance" / "batch-quality.json.gz"


@dataclass(frozen=True)
class TradingDates:
    code: str
    name: str
    isin: str | None
    first_trade: date | None
    last_trade: date
    sources: tuple[str, ...]


RULES = (
    TradingDates("AQGX", "Starboard Investment Trust", None, None, date(2023, 3, 30),
                 ("https://infomemo.theocc.com/infomemos?number=52105",)),
    TradingDates("CTRU", "ARK Transparency ETF", "US00214Q8805", None, date(2022, 7, 26),
                 ("https://www.sec.gov/Archives/edgar/data/1579982/000110465922080847/tm2221379d1_497.htm",)),
    TradingDates("DVXV", "WEBs Defined Volatility XLV ETF", "US87166N8175", None, date(2026, 8, 26),
                 ("https://www.sec.gov/Archives/edgar/data/1580843/000121390026090266/ea0302118-01_497.htm",
                  "https://www.nasdaqtrader.com/content/newsalerts/2025/InfoCircular/DVXV_Circular_NQ.pdf")),
    TradingDates("FEMA", "Procure Disaster Recovery Strategy ETF", "US74280R3049",
                 date(2022, 6, 1), date(2024, 10, 17),
                 ("https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2022-53",
                  "https://www.sec.gov/Archives/edgar/data/1727398/000089418922008828/R2.htm",
                  "https://procureetfs.com/wp-content/uploads/2024/10/Disaster-Recovery-ETF-to-Close-Press-Release.pdf")),
)

# The Invesco filing lists all three funds and their last trading day.
INVESCO_2024 = "https://www.sec.gov/Archives/edgar/data/1657201/000119312524267884/d941760d497k.htm"
GLOBAL_X_CHINA_CLOSE = "https://www.sec.gov/Archives/edgar/data/1432353/000143235324000014/a497-internationalfundsrel.htm"
GLOBAL_X_CHINA_OPEN = "https://www.nyse.com/publicdocs/nyse/markets/nyse/rule-interpretations/2018/NYSE-RB-18-136.pdf"
GLOBAL_X_CHINA_LAST = date(2024, 2, 16)
GLOBAL_X_CHINA_FIRST = date(2018, 12, 11)
BATCH_RULES = (
    *RULES,
    TradingDates("ASHX", "Xtrackers MSCI China A Inclusion Equity ETF", "US2330515238",
                 None, date(2024, 3, 13),
                 ("https://www.sec.gov/Archives/edgar/data/1503123/000008805324000103/st_prosaistkr24-10.htm",)),
    TradingDates("BNE", "Blue Horizon BNE ETF", "US26922B3033",
                 date(2020, 12, 8), date(2024, 9, 26),
                 ("https://nasdaqtrader.com/content/newsalerts/2020/infocircular/BNEcircular.pdf",
                  "https://www.sec.gov/Archives/edgar/data/1540305/000139834422013065/fp0077250_ncsrs.htm",
                  "https://www.sec.gov/Archives/edgar/data/1540305/000089418924005007/bne-liquidationstickerx082.htm")),
    TradingDates("BSCO", "Invesco BulletShares 2024 Corporate Bond ETF", "US46138J8412",
                 None, date(2024, 12, 13), (INVESCO_2024,)),
    TradingDates("BSJO", "Invesco BulletShares 2024 High Yield Corporate Bond ETF", "US46138J8339",
                 None, date(2024, 12, 13), (INVESCO_2024,)),
    TradingDates("BSMO", "Invesco BulletShares (R) 2024 Municipal Bond ETF", "US46138J5368",
                 None, date(2024, 12, 13), (INVESCO_2024,)),
    TradingDates("CHIH", "Global X MSCI China Health Care ETF", "US37954Y5419",
                 GLOBAL_X_CHINA_FIRST, GLOBAL_X_CHINA_LAST,
                 (GLOBAL_X_CHINA_OPEN,
                  "https://www.sec.gov/Archives/edgar/data/1432353/000143235324000016/ck0001432353-20221031.htm")),
    TradingDates("CHIE", "Global X MSCI China Energy ETF", "US37950E5078",
                 None, GLOBAL_X_CHINA_LAST, (GLOBAL_X_CHINA_CLOSE,)),
    TradingDates("CHII", "Global X MSCI China Industrials ETF", "US37950E7058",
                 None, GLOBAL_X_CHINA_LAST, (GLOBAL_X_CHINA_CLOSE,)),
    TradingDates("CHIK", "Global X MSCI China Information Technology ETF", "US37954Y5336",
                 GLOBAL_X_CHINA_FIRST, GLOBAL_X_CHINA_LAST, (GLOBAL_X_CHINA_OPEN, GLOBAL_X_CHINA_CLOSE)),
    TradingDates("CHIM", "Global X MSCI China Materials ETF", "US37950E2422",
                 None, GLOBAL_X_CHINA_LAST, (GLOBAL_X_CHINA_CLOSE,)),
    TradingDates("CHIR", "Global X MSCI China Real Estate ETF", "US37954Y5252",
                 GLOBAL_X_CHINA_FIRST, GLOBAL_X_CHINA_LAST,
                 (GLOBAL_X_CHINA_OPEN, GLOBAL_X_CHINA_CLOSE,
                  "https://www.sec.gov/Archives/edgar/data/1777469/000177746922000003/2022Q1v2.xml",
                  "https://www.sec.gov/Archives/edgar/data/1432353/000143235322000466/ck0001432353-20221031.htm",
                  "https://infomemo.theocc.com/infomemos?number=51483")),
    TradingDates("CHIS", "Global X MSCI China Consumer Staples ETF", "US37954Y5583",
                 GLOBAL_X_CHINA_FIRST, GLOBAL_X_CHINA_LAST, (GLOBAL_X_CHINA_OPEN, GLOBAL_X_CHINA_CLOSE)),
    TradingDates("CHIX", "Global X MSCI China Financials ETF", "US37950E6068",
                 None, GLOBAL_X_CHINA_LAST, (GLOBAL_X_CHINA_CLOSE,)),
    TradingDates("EMFM", "Global X Next Emerging & Frontier ETF", "US37950E2182",
                 None, date(2024, 5, 17),
                 ("https://www.sec.gov/Archives/edgar/data/1432353/000143235324000327/ck0001432353-20231031.htm",
                  "https://infomemo.theocc.com/infomemos?number=54631")),
)

# Venue and normalized price digest reviewed at the first verified checkpoint.
# Appending other receipts keeps these inputs usable. A changed history needs a new review.
BATCH_INPUTS = {
    "AQGX": ("NYSE ARCA", "f54a6d3152aa45833a5ea9494b0f6e6a5dac9973f3e7f79321ea066e71147af8"),
    "ASHX": ("NYSE ARCA", "7594330649f4f87c9df16f8b6ddeefacda173556133a1904214eaab8be311bcb"),
    "BNE": ("NYSE ARCA", "007f0adaf805f0f1d42c292a79a49e21b8b53ac7cce585b73f69fe78f19b9d2b"),
    "BSCO": ("NASDAQ", "e668617de866f0a181af016c5ecebf967a478f382a239d8802162d0391fa073d"),
    "BSJO": ("NASDAQ", "1f3c867d9e6ae40f701d007bf2aed2af8c59fea849c44c6b33dddcb29288a310"),
    "BSMO": ("NASDAQ", "00a617169e2f4876bd83e1f74cab636e00b6559470d143617bd8fb53ee38a5f1"),
    "CHIE": ("NYSE ARCA", "987ff48324738cf98f8fcb663d66a7be038f5fd2cbae7feda39f2f8d1f0378c5"),
    "CHIH": ("NYSE ARCA", "e5e90626be3d9f83859b3c81486f6f16a3e25a8bbcba5d993f7167fad92730e2"),
    "CHII": ("NYSE ARCA", "00dc4e8374c54cc9dcb6c64981e8c70be07c68c7932ad3381f460a367df28d04"),
    "CHIK": ("NYSE ARCA", "1447290cf0bd76f1ff0240836a0c6d09d013e1e5968f8d4448ca2509127b6227"),
    "CHIM": ("NYSE ARCA", "1693eae725062afdbf91f00981c386976a3617b7f6fad623a943f510d6a95a41"),
    "CHIR": ("NYSE ARCA", "d7908618b7862c4e011cec983df51a0e0a3a995a9c34c2239b9e7ab0bbf39bb9"),
    "CHIS": ("NYSE ARCA", "8d4527febfcb3b2de999f972b7c5290637a59eab3f2bc30e2470c3a8e06ffba4"),
    "CHIX": ("NYSE ARCA", "25857dd204ce42237b095791241e85df4ea62fe749f866896464759c7b83a846"),
    "CTRU": ("BATS", "b8fc8d6fefa13dfba8dde7a4603ca3919109416595fbeb53243f0f9e19054a44"),
    "DVXV": ("NASDAQ", "ee225dce1ee1b31e3aa76ca9f3c9c622a091dd360db486bb4beebe1f87075b89"),
    "EMFM": ("NYSE ARCA", "e3ba9b23a1e38841df61922c21ea79014cee373eba929cb16a135b1b76b44938"),
    "FEMA": ("NASDAQ", "c78d70853c747d9cc111d0d782cd3cc3622acb8701ad57f061d80186b8957a8f"),
}

PRICE_ROWS = """
    SELECT id AS receipt,ordinal,session,sha256,open_price,high,low,close_price,adjusted_close,volume
    FROM world_prices WHERE market='US' AND code=? ORDER BY session,id,ordinal
"""


def classify(session, rule):
    if rule.first_trade is not None and session < rule.first_trade:
        return "before_first_trade"
    if session > rule.last_trade:
        return "after_last_trade"
    return None


def history_preview(rule, prices):
    excluded = []
    retained = []
    for price in prices:
        reason = classify(price["session"], rule)
        if reason:
            excluded.append(dict(price, reason=reason))
        else:
            retained.append(price)
    history = dict(**asdict(rule), market="US", source_rows=len(prices), retained_rows=len(retained),
                   excluded_rows=len(excluded),
                   before_first_trade=sum(p["reason"] == "before_first_trade" for p in excluded),
                   after_last_trade=sum(p["reason"] == "after_last_trade" for p in excluded),
                   source_rows_sha256=digest(json_bytes(prices)))
    return history, retained, excluded


def review(db, *, include_prices=False):
    """Bind each exclusion to the reviewed directory identity and original row."""
    world_database.check_schema(db)
    (checkpoint,) = db.execute("SELECT * FROM checkpoint").fetchall()
    historian.require(checkpoint[:3] == (VINTAGE, world_database.SCHEMA, world_database.SCREEN_VERSION)
                      and checkpoint[4] == SOURCE_SHA256, "Use the reviewed projection checkpoint")
    historian.require(checkpoint[5] == world_database.table_checks(db), "Projection table checks failed")
    report = dict(rule_version=RULE_VERSION, vintage=VINTAGE, responses=checkpoint[3],
                  projection_key=world_database._projection_key(checkpoint), source_sha256=SOURCE_SHA256,
                  research_authorized=False, histories=[])
    for rule in RULES:
        identity = db.execute("""
            SELECT name,isin,population FROM listings WHERE market='US' AND code=? AND addressable
        """, [rule.code]).fetchall()
        historian.require(identity == [(rule.name, rule.isin, "delisted")], f"Directory identity changed for {rule.code}")
        prices = rows(db, PRICE_ROWS, [rule.code])
        historian.require(prices, f"Missing source prices for {rule.code}")
        history, retained, excluded = history_preview(rule, prices)
        history["excluded_keys"] = [{k: p[k] for k in ("receipt", "ordinal", "session", "sha256", "reason")}
                                    for p in excluded]
        if include_prices:
            history.update(retained_prices=retained, excluded_prices=excluded)
        report["histories"].append(history)
    return report


def boundary_candidates(db, histories):
    """Rank the observed boundary rows that have no dated exclusion proposal."""
    candidates = rows(db, """
        WITH directory AS (
            SELECT market,code,population,asset_class,venue,name,isin
            FROM listings WHERE market='US' AND addressable
            QUALIFY count(*) OVER (PARTITION BY market,code)=1
        ), bounds AS (
            SELECT d.code,d.name,d.isin,d.venue,p.screen_status,p.id AS receipt,p.sha256,
                   count(*) AS source_rows,min(session) AS first_bar,max(session) AS last_bar,
                   min(session) FILTER (volume IS DISTINCT FROM 0) AS first_nonzero_or_unknown,
                   max(session) FILTER (volume IS DISTINCT FROM 0) AS last_nonzero_or_unknown
            FROM directory d JOIN world_prices p ON d.market=p.market AND d.code=p.code
            WHERE d.population='delisted' AND d.asset_class='ETF'
              AND p.screen_status IN ('SCREENED','REVIEW')
            GROUP BY ALL HAVING count(*) FILTER (volume>0)>0
        )
        SELECT b.*,count(*) FILTER (p.session<b.first_nonzero_or_unknown) AS leading_zero_volume_rows,
               count(*) FILTER (p.session>b.last_nonzero_or_unknown) AS trailing_zero_volume_rows
        FROM bounds b JOIN prices p ON p.id=b.receipt
        GROUP BY ALL HAVING leading_zero_volume_rows+trailing_zero_volume_rows>0
    """)
    proposals = {history["code"]: history["excluded_prices"] for history in histories}
    for candidate in candidates:
        same_receipt = [p["session"] for p in proposals.get(candidate["code"], ())
                        if p["receipt"] == candidate["receipt"]]
        leading = sum(session < candidate["first_nonzero_or_unknown"] for session in same_receipt)
        trailing = sum(session > candidate["last_nonzero_or_unknown"] for session in same_receipt)
        candidate.update(unresolved_leading_rows=candidate["leading_zero_volume_rows"] - leading,
                         unresolved_trailing_rows=candidate["trailing_zero_volume_rows"] - trailing)
    return sorted(candidates, key=lambda c: (-max(c["unresolved_leading_rows"], c["unresolved_trailing_rows"]),
                                             c["code"], c["receipt"]))


def verified_checkpoint(db, quality):
    """Bind a replay-verified quality report to the projection being read."""
    world_database.check_schema(db)
    (saved,) = db.execute("SELECT * FROM checkpoint").fetchall()
    vintage, schema, screen, responses, source_hash, table_checks = saved
    historian.require((vintage, schema, screen) == (VINTAGE, world_database.SCHEMA, world_database.SCREEN_VERSION),
                      "Unsupported batch preview projection")
    checkpoint = dict(vintage=vintage, schema=schema, screen_version=screen, responses=responses,
                      source_sha256=source_hash, projection_key=world_database._projection_key(saved))
    quality_checkpoint = quality.get("checkpoint")
    historian.require(quality.get("projection_verified") is True
                      and isinstance(quality_checkpoint, dict)
                      and all(quality_checkpoint.get(key) == value for key, value in checkpoint.items()),
                      "Batch preview requires a matching replay-verified quality snapshot")
    historian.require(table_checks == world_database.table_checks(db), "Projection table checks failed")
    return checkpoint


def reviewed_histories(db, *, codes=None):
    """Resolve reviewed trading-date rules for all histories or explicit US codes."""
    registered = {rule.code for rule in BATCH_RULES}
    historian.require(len(registered) == len(BATCH_RULES) and registered == BATCH_INPUTS.keys(),
                      "Batch rules and reviewed inputs must match uniquely")
    histories, skipped = [], []
    for rule in sorted(BATCH_RULES, key=lambda entry: entry.code):
        if codes is not None and rule.code not in codes:
            continue
        historian.require(rule.sources and (rule.first_trade is None or rule.first_trade <= rule.last_trade),
                          f"Invalid reviewed trading dates or sources for {rule.code}")
        identity = db.execute("""
            SELECT name,isin,population,venue,asset_class FROM listings
            WHERE market='US' AND code=? AND addressable
        """, [rule.code]).fetchall()
        venue, expected_prices = BATCH_INPUTS[rule.code]
        if identity != [(rule.name, rule.isin, "delisted", venue, "ETF")]:
            skipped.append(dict(code=rule.code, reason="missing_or_changed_directory_identity"))
            continue
        coverage = db.execute("SELECT screen_status FROM coverage WHERE market='US' AND code=?",
                              [rule.code]).fetchone()
        if not coverage or coverage[0] not in {"SCREENED", "REVIEW"}:
            skipped.append(dict(code=rule.code, reason="missing_incomplete_or_blocked_history"))
            continue
        prices = rows(db, PRICE_ROWS, [rule.code])
        if not prices:
            skipped.append(dict(code=rule.code, reason="missing_prices"))
            continue
        history, _, excluded = history_preview(rule, prices)
        if history["source_rows_sha256"] != expected_prices:
            skipped.append(dict(code=rule.code, reason="reviewed_price_history_changed"))
            continue
        history.update(venue=venue, screen_status=coverage[0], operation="exclude_from_venue_trading_input",
                       excluded_prices=excluded)
        evidence = dict(**asdict(rule), market="US", venue=venue)
        history["evidence_sha256"] = digest(json_bytes(evidence))
        histories.append(history)
    return histories, skipped


def batch_preview(db, quality):
    """Require a verified checkpoint and preview exact dated changes within it."""
    checkpoint = verified_checkpoint(db, quality)
    histories, skipped = reviewed_histories(db)
    candidates = boundary_candidates(db, histories)
    candidate_codes = {c["code"] for c in candidates}
    proposed_codes = {h["code"] for h in histories if h["excluded_rows"]}
    unresolved_codes = {c["code"] for c in candidates if c["unresolved_leading_rows"] or c["unresolved_trailing_rows"]}
    counts = dict(reviewed_histories=len(histories), changed_histories=len(proposed_codes),
                  quarantined_rows=sum(h["excluded_rows"] for h in histories),
                  retained_rows_in_reviewed_histories=sum(h["retained_rows"] for h in histories),
                  candidate_histories=len(candidate_codes),
                  candidate_histories_without_proposals=len(candidate_codes - proposed_codes),
                  candidate_histories_with_unresolved_rows=len(unresolved_codes))
    return dict(preview_version=BATCH_VERSION, rule="venue-trading-dates", rule_version=RULE_VERSION,
                checkpoint=checkpoint, research_authorized=False, histories=histories, skipped_rules=skipped,
                counts=counts, candidates=candidates)


def _proposals(preview):
    proposals = {}
    for history in preview["histories"]:
        for price in history["excluded_prices"]:
            key = (history["market"], history["code"], price["receipt"], price["ordinal"])
            expected = {field: value for field, value in price.items() if field != "reason"}
            proposals[key] = dict(market=history["market"], code=history["code"], receipt=price["receipt"],
                                  ordinal=price["ordinal"], session=str(price["session"]), reason=price["reason"],
                                  expected_sha256=digest(json_bytes(expected)),
                                  evidence_sha256=history["evidence_sha256"])
    return proposals


def _unresolved(preview):
    return {(c["code"], c["receipt"]): (c["unresolved_leading_rows"], c["unresolved_trailing_rows"])
            for c in preview["candidates"]
            if c["unresolved_leading_rows"] or c["unresolved_trailing_rows"]}


def preview_changes(previous, current):
    """Compare exact proposals and retain unmatched history identities for review."""
    before, after = _proposals(previous), _proposals(current)
    old_queue, queue = _unresolved(previous), _unresolved(current)
    old_skipped = {r["code"]: r["reason"] for r in previous["skipped_rules"]}
    new_skips = [r for r in current["skipped_rules"] if old_skipped.get(r["code"]) != r["reason"]]
    return dict(new_proposals=[after[k] for k in sorted(after.keys() - before.keys())],
                removed_proposals=[before[k] for k in sorted(before.keys() - after.keys())],
                revised_proposals=[dict(before=before[k], after=after[k])
                                   for k in sorted(before.keys() & after.keys()) if before[k] != after[k]],
                newly_unresolved=[dict(code=code, receipt=receipt)
                                  for code, receipt in sorted(queue.keys() - old_queue.keys())],
                revised_unresolved=[dict(code=k[0], receipt=k[1],
                                         before=dict(leading=old_queue[k][0], trailing=old_queue[k][1]),
                                         after=dict(leading=queue[k][0], trailing=queue[k][1]))
                                    for k in sorted(old_queue.keys() & queue.keys()) if old_queue[k] != queue[k]],
                no_longer_unresolved=[dict(code=code, receipt=receipt)
                                      for code, receipt in sorted(old_queue.keys() - queue.keys())],
                newly_skipped_rules=new_skips)


def publish_preview(database, quality, path):
    """Replace the private preview only after verifying the current projection and prior lineage."""
    current = quality["checkpoint"]
    historian.require(quality["projection_verified"] is True, "Cleaning preview requires verified quality")
    rules_sha256 = digest(json_bytes(dict(version=BATCH_VERSION, rules=BATCH_RULES, inputs=BATCH_INPUTS)))
    reset = None
    previous = None
    try:
        if path.exists() or path.is_symlink():
            saved = world_quality.read_snapshot(path)["report"]
            if saved["report_version"] == PUBLISHED_VERSION and saved["preview"]["preview_version"] == BATCH_VERSION:
                previous = saved
            else:
                reset = "preview_version_changed"
    except world_quality.InvalidSnapshot:
        reset = "invalid_snapshot"

    old = previous["checkpoint"] if previous is not None else None
    delta = quality.get("changes")
    if old == current and previous["rules_sha256"] == rules_sha256:
        published, state = previous, "reused"
    else:
        config = {"threads": 2, "memory_limit": "1GB", "max_temp_directory_size": "0MB"}
        with duckdb.connect(str(database), read_only=True, config=config) as db:
            db.begin()
            preview = batch_preview(db, quality)
            if old is not None and old != current:
                historian.require(old["responses"] < current["responses"],
                                  "Prior cleaning checkpoint is newer or diverged")
                if not delta or delta["from_checkpoint"] != old:
                    lineage, prior = world_quality.receipt_lineage(db, prior_count=old["responses"])
                    historian.require(lineage == current["receipt_lineage_sha256"]
                                      and prior == old["receipt_lineage_sha256"],
                                      "Cleaning checkpoints have different receipt histories")
        changes = None if previous is None else preview_changes(previous["preview"], preview)
        published = dict(report_version=PUBLISHED_VERSION, research_authorized=False, checkpoint=current,
                         previous_checkpoint=old, rules_sha256=rules_sha256, preview=preview, changes=changes)
        world_quality.write_snapshot(path, published, [], replace=True)
        state = "baseline" if previous is None else "compared"
    status = dict(file=path.name, checkpoint=current, state=state, counts=published["preview"]["counts"])
    if published["changes"] is not None:
        status["changes"] = {name: len(items) for name, items in published["changes"].items()}
        status["previous_checkpoint"] = published["previous_checkpoint"]
    if reset:
        status["comparison_reset"] = reset
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--batch", action="store_true", help="Preview reviewed rules and rank other histories")
    parser.add_argument("--quality-snapshot", type=Path, help="Verified snapshot for --batch")
    parser.add_argument("--read-published", type=Path, help="Print an automatic preview and its change report")
    parser.add_argument("--out", type=Path, help="Write a new private preview or reviewed export")
    args = parser.parse_args()
    if args.quality_snapshot and not args.batch:
        parser.error("--quality-snapshot requires --batch")
    if args.read_published and (args.batch or args.out):
        parser.error("--read-published cannot generate a preview or write an export")
    try:
        if args.read_published:
            saved = world_quality.read_snapshot(args.read_published)["report"]
            historian.require(saved.get("report_version") == PUBLISHED_VERSION and "preview" in saved,
                              "Use a published trading-date preview")
            print(json_bytes(saved).decode(), end="")
            return
        with duckdb.connect(str(args.database), read_only=True) as db:
            db.begin()
            if args.batch:
                snapshot = world_quality.read_snapshot(args.quality_snapshot or DEFAULT_QUALITY)
                result = batch_preview(db, snapshot["report"])
            else:
                result = review(db, include_prices=args.out is not None)
        if args.out is not None:
            record(args.out, result)
        if args.batch:
            print(json.dumps(dict(checkpoint=result["checkpoint"], counts=result["counts"],
                                  skipped_rules=result["skipped_rules"]), indent=2))
            return
        summary = {h["code"]: {k: h[k] for k in ("source_rows", "retained_rows", "excluded_rows",
                                                "before_first_trade", "after_last_trade")}
                   for h in result["histories"]}
        print(json.dumps(dict(checkpoint=result["source_sha256"], histories=summary), indent=2))
    except (OSError, ValueError, duckdb.Error) as exc:
        parser.exit(1, f"Could not review trading dates ({exc})\n")


if __name__ == "__main__":
    main()
