"""Search a verified worldwide checkpoint for US ETF candidates before pinning a panel."""

import json
from collections import Counter

import duckdb

from quantlab import world_clean_dataset as clean, world_quality, world_trade_dates
from quantlab.codec import json_bytes
from quantlab.historian import require


def search(database, quality_path, sessions, codes, inspect_panel):
    """Match the roadmap's structural screen. Full event checks require the scoped export."""
    if codes:
        clean.scope([f"US:{code}" for code in codes])
    report = world_quality.read_snapshot(quality_path)["report"]
    require(report["report_version"] == world_quality.VERSION and report["research_authorized"] is False,
            "Unsupported quality report")
    with duckdb.connect(str(database), read_only=True, config=clean.CONFIG) as db:
        db.begin()
        checkpoint = world_trade_dates.verified_checkpoint(db, report)
        lineage, _ = world_quality.receipt_lineage(db, through=checkpoint["responses"])
        require(lineage == report["checkpoint"]["receipt_lineage_sha256"], "Different receipt history")
        checkpoint["receipt_lineage_sha256"] = lineage
        rows = world_quality.rows(db, """
            WITH wanted AS (SELECT unnest(?::DATE[]) AS session),
            identity AS (
                SELECT code, count(*) AS identities, any_value(name) AS name,
                       any_value(venue) AS venue, any_value(currency) AS currency,
                       any_value(isin) AS isin, any_value(population) AS population
                FROM listings WHERE market='US' AND addressable
                GROUP BY code HAVING bool_or(asset_class='ETF')
            ), bars AS (
                SELECT code, count(*) AS observations, count(DISTINCT session) AS distinct_dates,
                       count(DISTINCT w.session) AS matched,
                       count(*) FILTER (WHERE NOT coalesce(close_price>0 AND adjusted_close>0, false)) AS invalid
                FROM world_prices LEFT JOIN wanted w USING(session)
                WHERE market='US' AND session BETWEEN ? AND ? GROUP BY code
            )
            SELECT i.*, c.screen_status, c.price_rows, c.dividend_rows, c.split_rows,
                   coalesce(b.observations,0) AS observations,
                   coalesce(b.observations-b.distinct_dates,0) AS duplicates,
                   coalesce(b.distinct_dates-b.matched,0) AS extra_sessions,
                   ? - coalesce(b.matched,0) AS missing_sessions, coalesce(b.invalid,0) AS invalid
            FROM identity i JOIN coverage c USING(code) LEFT JOIN bars b USING(code)
            WHERE c.market='US' AND (? IS NULL OR i.code IN (SELECT unnest(?::VARCHAR[])))
            ORDER BY i.code
        """, [sessions, sessions[0], sessions[-1], len(sessions), codes, codes])
    for item in rows:
        reasons = []
        if item["identities"] != 1 or not (item["isin"] or "").strip():
            reasons.append("ambiguous or missing identity")
        if item["currency"] != "USD" or (item["venue"] or "").upper().strip() not in world_quality.VENUES:
            reasons.append("unsupported units or venue")
        if item["screen_status"] != "SCREENED":
            reasons.append(item["screen_status"])
        for field in ("price_rows", "dividend_rows", "split_rows"):
            if item[field] is None:
                reasons.append(f"missing {field} response")
        for field in ("missing_sessions", "extra_sessions", "duplicates", "invalid"):
            if item[field]:
                reasons.append(field)
        item["reasons"] = reasons
    candidates = [item for item in rows if not item["reasons"]]
    result = dict(state="COVERAGE_ONLY", research_authorized=False, checkpoint=checkpoint,
                  start=sessions[0], through=sessions[-1], expected_sessions=len(sessions),
                  candidates=len(candidates), examined=len(rows),
                  candidate_population=dict(Counter(item["population"] for item in candidates)),
                  exclusion_counts=dict(Counter(reason for item in rows for reason in item["reasons"])),
                  unavailable=sorted(set(codes or []) - {row["code"] for row in rows}), instruments=rows)
    if codes:
        # Full-history flags can refer to rows outside the requested dates.
        # Let the v2 exporter decide which blocked histories are cleanable.
        result["blockers"] = {f"US:{code}": ["No started US ETF history"] for code in result["unavailable"]}
        for item in rows:
            if item["identities"] != 1 or item["screen_status"] == "PARTIAL":
                result["blockers"][f"US:{item['code']}"] = item["reasons"]
        if result["blockers"]:
            result["state"] = "BLOCKED"
            return result
        try:
            dataset = clean.build(database, report, [f"US:{code}" for code in codes])
        except clean.UnusableHistory as exc:
            result["state"] = "BLOCKED"
            result["blockers"][exc.address] = [str(exc)]
            return result
        diagnostics, _ = inspect_panel(json.loads(json_bytes(dataset["body"])), sessions)
        result.update(state=diagnostics["state"], panel=diagnostics)
        result["blockers"] = {address: item["blockers"] for address, item in diagnostics["instruments"].items()
                              if item["blockers"]}
    return result
