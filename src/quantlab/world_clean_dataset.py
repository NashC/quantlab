"""Build and replay a private, scoped venue-trading dataset from a verified projection."""

import argparse
import json
import os
from pathlib import Path
import stat

import duckdb

from quantlab import historian as h, world_database, world_quality, world_trade_dates as dates, world_venue_calendar
from quantlab.codec import digest, json_bytes
from quantlab.records import record
from quantlab.world_quality import rows

VERSION = 2
MAX_ADDRESSES = 12
MAX_SOURCE_ROWS = 100_000
MAX_ARTIFACT_BYTES = 96 << 20
CONFIG = {"threads": 2, "memory_limit": "1GB", "max_temp_directory_size": "0MB"}

PRICE_ROWS = """
    SELECT id AS receipt,ordinal,session,sha256,open_price,high,low,close_price,adjusted_close,volume
    FROM world_prices WHERE market=? AND code=? ORDER BY session,id,ordinal
"""
ACTION_ROWS = {
    "div": """
        SELECT id AS receipt,ordinal,ex_date,sha256,currency,original_amount,adjusted_amount,
               declared,recorded,payable,period
        FROM world_distributions WHERE market=? AND code=? ORDER BY ex_date,id,ordinal
    """,
    "splits": """
        SELECT id AS receipt,ordinal,ex_date,sha256,terms
        FROM world_splits WHERE market=? AND code=? ORDER BY ex_date,id,ordinal
    """,
}


def scope(addresses):
    addresses = tuple(addresses)
    h.require(1 <= len(addresses) <= MAX_ADDRESSES, f"Use 1 to {MAX_ADDRESSES} explicit addresses")
    fields = [item.split(":") for item in addresses if isinstance(item, str)]
    h.require(len(fields) == len(addresses) and
              all(len(pair) == 2 and h.MARKET.fullmatch(pair[0]) and h.ENCODED_SYMBOL.fullmatch(pair[1])
                  for pair in fields), "Use MARKET:CODE addresses")
    keys = sorted(tuple(pair) for pair in fields)
    h.require(len(set(keys)) == len(keys), "Duplicate dataset address")
    return keys


class UnusableHistory(ValueError):
    """Dataset eligibility failure, distinct from an invalid projection or failed replay."""

    def __init__(self, address, message):
        self.address = address
        super().__init__(message)


def instrument(db, market, code):
    key = f"{market}:{code}"
    identities = rows(db, """
        SELECT l.id AS receipt,l.ordinal,r.sha256,r.received AS observed_at,
               l.name,l.isin,l.population,l.asset_class,l.venue,l.currency
        FROM listings l JOIN receipts r ON l.id=r.id
        WHERE l.market=? AND l.code=? AND l.addressable
    """, [market, code])
    if len(identities) != 1 or not all(identities[0][k] for k in ("venue", "currency", "asset_class")):
        raise UnusableHistory(key, f"Missing or ambiguous venue and quote identity for {key}")
    receipts = rows(db, """
        SELECT id AS receipt,kind,sha256,source_rows,received,intake_state
        FROM receipts WHERE market=? AND code=? ORDER BY id
    """, [market, code])
    coverage = db.execute("SELECT screen_status FROM coverage WHERE market=? AND code=?", [market, code]).fetchone()
    if ({receipt["kind"] for receipt in receipts} != set(h.KINDS) or len(receipts) != len(h.KINDS)
            or not coverage or coverage[0] not in {"SCREENED", "REVIEW", "BLOCK"}):
        raise UnusableHistory(key, f"Missing or incomplete history for {key}")
    findings = rows(db, """
        SELECT severity,kind,reason,occurrences,detail FROM findings
        WHERE market=? AND code=? ORDER BY severity,kind,reason,occurrences,detail
    """, [market, code])
    return dict(market=market, code=code, listing=identities[0], receipts=receipts,
                screen_status=coverage[0], source_findings=findings)


def row_key(row):
    return row["receipt"], row["ordinal"]


def partition(prices, rule, zero_keys=()):
    expected = {row_key(price): price for price in rule["excluded_prices"]} if rule else {}
    h.require(not rule or len(expected) == len(rule["excluded_prices"]), "Duplicate reviewed price row")
    retained, excluded = [], []
    trading_count = 0
    for price in prices:
        key = row_key(price)
        proposal = expected.pop(key, None)
        if proposal is not None:
            reason = proposal["reason"]
            original = {key: value for key, value in proposal.items() if key != "reason"}
            h.require(price == original, "Reviewed exclusion differs from projected price")
            excluded.append(dict(original=price, expected_sha256=digest(json_bytes(original)),
                                 reason=reason, evidence_sha256=rule["evidence_sha256"]))
            trading_count += 1
        elif key in zero_keys:
            excluded.append(dict(original=price, expected_sha256=digest(json_bytes(price)),
                                 reason="all_zero_price_bar", evidence_sha256=price["sha256"]))
        else:
            retained.append(price)
    h.require(not expected, "Reviewed exclusion is absent from the projection")
    if rule:
        h.require(len(prices) - trading_count == rule["retained_rows"] and trading_count == rule["excluded_rows"],
                  "Applied row counts differ from reviewed trading dates")
    # Verify manifest-only reversal, preserving separate observations on the same day.
    rebuilt = sorted([*retained, *(entry["original"] for entry in excluded)],
                     key=lambda price: (price["session"], *row_key(price)))
    source_sha256 = digest(json_bytes(prices))
    h.require(digest(json_bytes(rebuilt)) == source_sha256 and
              (not rule or rule["source_rows_sha256"] == source_sha256),
              "Reversing exclusions did not reproduce the normalized source")
    return retained, excluded, source_sha256


def history(db, identity, rule, *, apply_rules, version):
    address = [identity["market"], identity["code"]]
    prices = rows(db, PRICE_ROWS, address)
    key = ":".join(address)
    if not prices:
        raise UnusableHistory(key, f"No normalized prices for {key}")
    zero_keys = set()
    if version >= 2:
        zero_keys = set(db.execute(f"""
            SELECT id,ordinal FROM world_prices
            WHERE market=? AND code=? AND ({world_database.ALL_ZERO_BAR}) IS TRUE
        """, address).fetchall())
    if identity["screen_status"] == "BLOCK":
        blocks = [f for f in identity["source_findings"] if f["severity"] == "BLOCK"]
        if not (len(blocks) == 1 and blocks[0]["kind"] == "eod"
                and blocks[0]["reason"] == "invalid_close_or_volume"
                and blocks[0]["occurrences"] == len(zero_keys) > 0):
            raise UnusableHistory(key, f"Blocked history for {key}")
    exclusions = zero_keys if apply_rules else set()
    distributions = rows(db, ACTION_ROWS["div"], address)
    splits = rows(db, ACTION_ROWS["splits"], address)
    rejects = rows(db, """
        SELECT x.id AS receipt,x.ordinal,r.kind,x.reason FROM rejects x JOIN receipts r ON x.id=r.id
        WHERE r.market=? AND r.code=? ORDER BY x.id,x.ordinal
    """, address)
    by_kind = dict(eod=prices, div=distributions, splits=splits)
    for receipt in identity["receipts"]:
        kind = receipt["kind"]
        keys = [row_key(row) for row in by_kind[kind]]
        keys.extend(row_key(row) for row in rejects if row["kind"] == kind)
        h.require(len(keys) == len(set(keys)) == receipt["source_rows"] and
                  all(i == receipt["receipt"] and 0 <= ordinal < receipt["source_rows"] for i, ordinal in keys),
                  f"Normalized source row accounting failed for {':'.join(address)} {receipt['kind']}")

    retained, excluded, source_sha256 = partition(prices, rule, exclusions)
    if not retained:
        raise UnusableHistory(key, f"No usable trading rows remain for {key}")
    evidence = None if rule is None else {
        key: rule[key] for key in ("first_trade", "last_trade", "sources", "evidence_sha256")
    }
    listing = identity["listing"]
    calendar = world_venue_calendar.cohort_diagnostic(
        *address, venue=listing["venue"], isin=listing["isin"], quote_units=listing["currency"],
        sessions=[price["session"] for price in retained],
    )
    h.require(calendar is None or calendar["state"] != "directory_mismatch",
              f"Directory does not match the reviewed venue sample for {':'.join(address)}")
    cleanup = "all_zero_price_bars" if exclusions else "no_reviewed_rule"
    if rule:
        cleanup = "reviewed_trading_dates"
    result = dict(
        **identity, cleanup=cleanup if apply_rules else "disabled",
        trading_dates=evidence, venue_calendar=calendar, observed_span=dict(first=prices[0]["session"], last=prices[-1]["session"]),
        retained_span=dict(first=retained[0]["session"], last=retained[-1]["session"]),
        source_prices_sha256=source_sha256, prices=retained, exclusions=excluded,
        distributions=distributions, splits=splits, rejected_rows=rejects,
        counts=dict(source_price_rows=len(prices), retained_price_rows=len(retained), excluded_price_rows=len(excluded),
                    distribution_rows=len(distributions), split_rows=len(splits), reject_rows=len(rejects)),
    )
    if version >= 2:
        retained_sessions = {price["session"] for price in retained}
        zero_sessions = {price["session"] for price in prices if row_key(price) in exclusions}
        result["missing_zero_bar_sessions"] = sorted(zero_sessions - retained_sessions)
        result["counts"]["excluded_all_zero_price_rows"] = len(exclusions)
    return result


def build(database, quality, addresses, *, apply_rules=True, version=VERSION):
    keys = scope(addresses)
    h.require(type(version) is int and version in (1, VERSION), "Unsupported dataset version")
    h.require(type(apply_rules) is bool, "Invalid trading-date rule setting")
    h.require(quality.get("report_version") == world_quality.VERSION, "Unsupported quality report version")
    with duckdb.connect(str(database), read_only=True, config=CONFIG) as db:
        db.begin()
        checkpoint = dates.verified_checkpoint(db, quality)
        lineage, _ = world_quality.receipt_lineage(db, through=checkpoint["responses"])
        h.require(lineage == quality["checkpoint"].get("receipt_lineage_sha256"),
                  "Quality snapshot has different receipt history")
        checkpoint["receipt_lineage_sha256"] = lineage
        identities = [instrument(db, market, code) for market, code in keys]
        h.require(sum(receipt["source_rows"] for item in identities for receipt in item["receipts"]) <= MAX_SOURCE_ROWS,
                  "Too many scoped source rows. Split the requested dataset")
        codes = {code for market, code in keys if market == "US"} if apply_rules else set()
        applied, skipped = dates.reviewed_histories(db, codes=codes)
        h.require(not skipped, f"Reviewed trading-date rules no longer match the projection: {skipped}")
        rules_by_code = {rule["code"]: rule for rule in applied}
        histories = [history(db, item, rules_by_code.get(item["code"]) if item["market"] == "US" else None,
                             apply_rules=apply_rules, version=version) for item in identities]
    rules = [rule for rule in dates.BATCH_RULES if rule.code in codes]
    inputs = {rule.code: dates.BATCH_INPUTS[rule.code] for rule in rules}
    rule_digest = digest(json_bytes(dict(version=dates.RULE_VERSION, rules=rules, inputs=inputs)))
    body = dict(dataset_version=version, scope=[f"{market}:{code}" for market, code in keys], checkpoint=checkpoint,
                trading_date_rules_enabled=apply_rules, trading_date_rule_version=dates.RULE_VERSION,
                trading_date_rules_sha256=rule_digest, adjusted_close_convention="source_as_delivered",
                research_authorized=False, histories=histories)
    if version >= 2:
        body["all_zero_bar_rule_version"] = world_database.ALL_ZERO_BAR_RULE_VERSION
    encoded = json_bytes(body)
    h.require(len(encoded) < MAX_ARTIFACT_BYTES - 256, "Dataset artifact exceeds the export size limit")
    return dict(body=body, sha256=digest(encoded))


def replay(database, quality, path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        mode = os.fstat(source.fileno()).st_mode
        h.require(stat.S_ISREG(mode) and mode & 0o077 == 0, "Use a private regular dataset artifact")
        raw = source.read(MAX_ARTIFACT_BYTES + 1)
    h.require(len(raw) <= MAX_ARTIFACT_BYTES, "Dataset artifact exceeds the replay size limit")
    saved = json.loads(raw)
    h.require(isinstance(saved, dict) and isinstance(saved.get("body"), dict)
              and saved["body"].get("dataset_version") in (1, VERSION), "Unsupported dataset artifact")
    body = saved["body"]
    h.require(digest(json_bytes(body)) == saved.get("sha256"), "Dataset artifact checksum mismatch")
    current = quality["checkpoint"]
    h.require(all(current.get(key) == value for key, value in body["checkpoint"].items()),
              "Replay requires the artifact's exact verified checkpoint")
    rebuilt = build(database, quality, body["scope"], apply_rules=body["trading_date_rules_enabled"],
                    version=body["dataset_version"])
    h.require(json_bytes(rebuilt) == json_bytes(saved), "Dataset replay differs from the saved artifact")
    return rebuilt


def summary(artifact, state):
    body = artifact["body"]
    return dict(state=state, dataset_version=body["dataset_version"],
                projection_responses=body["checkpoint"]["responses"], research_authorized=False,
                histories={f"{item['market']}:{item['code']}": dict(cleanup=item["cleanup"],
                                                                 venue_calendar_state=item["venue_calendar"]["state"]
                                                                 if item["venue_calendar"] else None,
                                                                 **item["counts"])
                           for item in body["histories"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", action="append", metavar="MARKET:CODE", help="Repeat for the exact export scope")
    parser.add_argument("--database", type=Path, default=dates.DEFAULT_DATABASE)
    parser.add_argument("--quality-snapshot", type=Path, default=dates.DEFAULT_QUALITY)
    parser.add_argument("--without-exclusions", action="store_true", help="Rebuild the normalized source trading rows")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path, help="Write a new private dataset artifact")
    output.add_argument("--replay", type=Path, help="Rebuild and compare a saved private dataset")
    args = parser.parse_args()
    if args.out and not args.address:
        parser.error("--out requires at least one --address")
    if args.replay and (args.address or args.without_exclusions):
        parser.error("--replay uses the saved addresses and rule setting")
    try:
        quality = world_quality.read_snapshot(args.quality_snapshot)["report"]
        if args.replay:
            result = replay(args.database, quality, args.replay)
            state = "replayed"
        else:
            result = build(args.database, quality, args.address, apply_rules=not args.without_exclusions)
            record(args.out, result)
            state = "built"
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error) as exc:
        parser.exit(1, f"Could not {('replay' if args.replay else 'build')} cleaned dataset ({exc})\n")
    print(json.dumps(summary(result, state), indent=2))


if __name__ == "__main__":
    main()
