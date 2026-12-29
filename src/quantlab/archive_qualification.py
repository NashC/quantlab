"""Score-free, single-checkpoint US ETF qualification for broad exploratory panels."""
from quantlab import volume_basis
from collections import Counter
from datetime import date
from decimal import Context, Decimal, localcontext
import json
import re

import duckdb

from quantlab import explore, explore_inputs, instrument_rules, mandate_history, world_clean_dataset as clean
from quantlab import world_quality, world_trade_dates as dates
from quantlab.codec import json_bytes
from quantlab.historian import require


def _directory(db, days):
    # Count in SQL to prune incomplete histories before decoding any price records.
    # This is a necessary condition only. The scoped checks detect duplicate dates,
    # replaced sessions, exclusions and inconsistent corporate actions.
    return world_quality.rows(db, """
        WITH funds AS (
            SELECT code, count(*) AS identities, any_value(isin) AS isin,
                   any_value(currency) AS currency, any_value(venue) AS venue, any_value(name) AS name,
                   any_value(population) AS population
            FROM listings WHERE addressable AND market='US'
            GROUP BY code HAVING bool_or(asset_class='ETF')
        ), bars AS (
            SELECT code,count(*) AS observed FROM world_prices
            SEMI JOIN funds USING(code)
            WHERE market='US' AND session BETWEEN ? AND ?
            GROUP BY code
        )
        SELECT f.*, coalesce(b.observed,0) AS observed
        FROM funds f LEFT JOIN bars b USING(code) ORDER BY f.code
    """, [days[0],days[-1]])


def _blocked(item, counts, days):
    code, isin = item["code"], item["isin"]
    if item["identities"] != 1:
        return "Ambiguous US listing"
    if not re.fullmatch("[A-Z][A-Z0-9]{0,9}",code):
        return "Unsupported portfolio ticker"
    if not isin:
        return "Missing listing ISIN"
    if counts[isin] > 1:
        return "Duplicate ISIN in US ETF universe"
    if item["currency"] != "USD" or (item["venue"] or "").strip().upper() not in world_quality.VENUES:
        return "Unsupported currency or venue"
    if item["observed"] < len(days):
        return f'Insufficient price rows including warm-up ({item["observed"]} of {len(days)})'
    return None


def _classification(item, through, *, ambiguous=False):
    """Apply the catalog's discovery rules to this exact directory or pin only.

    Confidence describes the exposure field. Static rules cannot establish
    historical membership. Dated notices are informational and never used in
    scoring or in the eligibility decision.
    """
    result = dict(asset_class="Unknown", confidence="unknown",
                  classification_source="No exposure evidence", product_type="unknown",
                  direction="unknown", leverage="unknown", classification_review="ambiguous_identity",
                  classification_version=instrument_rules.VERSION, mandate_caveat="", issuer_target=None)
    if ambiguous or item["identities"] != 1:
        result["classification_source"] = "Ambiguous directory identity"
        return result
    # Older private pins can lack population. An omitted field must never
    # promote a ticker to a current issuer match.
    data = instrument_rules.classify(dict({"name":None,"population":None}, **item))
    asset = data["evidence"]["asset"]
    source = asset["evidence"]
    if source and asset["confidence"] == "moderate":
        source = "Name match · " + source
    result.update(asset_class=data["asset"].replace("_"," ").capitalize(),
                  confidence=asset["confidence"], classification_source=source or "No exposure evidence",
                  product_type=data["product"], direction=data["direction"], leverage=data["leverage"],
                  classification_review=data["review"], issuer_target=data["objective"])
    code = item["code"]
    if code in mandate_history.IDENTITIES and item["isin"] == mandate_history.IDENTITIES[code]:
        notices = sorted({(day, field.replace("_"," "))
                          for ticker,pub,day,_,field,*_ in mandate_history.events()
                          if ticker == code and max(pub, day) <= through})
        if notices:
            result["mandate_caveat"] = "Partial history · " + ", ".join(
                f"{day} {field}" for day,field in notices)
    return result


def _screen(directory, checkpoint, days, load, emit):
    require(len({i["code"] for i in directory}) == len(directory), "Duplicate ETF addresses")
    def normalized_isin(item):
        return (item["isin"] or "").strip().upper()

    counts = Counter(normalized_isin(item) for item in directory if item["identities"] == 1)
    records = []
    for item in sorted(directory,key=lambda i:i["code"]):
        code = item["code"]
        row = dict(code=code,venue=item["venue"] or "",state="BLOCKED",reasons=[],warnings=[])
        row["name"] = item.get("name") or ""
        # Preserve exact issuer identity matching before normalization for duplicate checks.
        isin = normalized_isin(item)
        row.update(_classification(item, days[-1], ambiguous=bool(isin and counts[isin]>1)))
        item = dict(item,isin=isin)
        records.append(row)
        reason = _blocked(item,counts,days)
        if reason:
            row["reasons"].append(reason)
            continue
        try:
            history = load(code)
        except clean.UnusableHistory as exc:
            row["reasons"].append(str(exc))
            continue
        report, panel = explore.inspect_panel(dict(checkpoint=checkpoint,histories=[history]),days)
        require(history["market"]=="US" and history["code"]==code and
                (history["listing"]["isin"] or "").strip().upper()==item["isin"],
                "History differs from its directory identity")
        status = report["instruments"]["US:"+code]
        row["warnings"] = list(status["warnings"])
        if status["blockers"]:
            row["reasons"] = status["blockers"][:5]
            if len(status["blockers"]) > 5:
                row["reasons"].append(f'{len(status["blockers"])-5} additional issues')
            continue
        require(report["state"] == "READY" and report["common_sessions"] == days
                and panel.keys() == {code} and [r["date"] for r in panel[code]] == days,
                "Incomplete reconstructed calendar")
        try:
            basis = volume_basis.history_basis(history)
        except (ValueError, KeyError, ZeroDivisionError):
            row["reasons"].append("Unverified volume basis")
            continue
        bars = {bar["session"]:bar for bar in history["prices"]}
        with localcontext(Context(prec=80)):
            for observation in panel[code]:
                bar = bars[observation["date"]]
                observation["dollar_volume"] = str(Decimal(str(bar["close_price"])) * basis.shares(bar["session"], bar["volume"]))
        emit(code,panel[code])
        row["state"] = "READY"
    return dict(checkpoint=checkpoint,instruments=records,research_authorized=False)


def qualify(source, days, emit):
    """Emit one reconstructed column at a time. Publish only after successful return."""
    require(type(days) is list and len(days) >= 2 and days == explore.sessions_for(
        date.fromisoformat(days[0]),date.fromisoformat(days[-1])), "Expected exact XNYS calendar")
    if "bundle" in source:
        require(set(source) <= {"bundle","handoff_sha256"}, "Use only one archive source")
        data, inputs = explore_inputs.read_bundle(**source)
        funds = [h for h in data["histories"] if h["market"]=="US" and h["listing"]["asset_class"]=="ETF"]
        histories = {h["code"]:h for h in funds}
        directory = [dict(h["listing"],code=h["code"], identities=1,
                          observed=sum(days[0] <= (p["session"] or "") <= days[-1] for p in h["prices"]))
                     for h in funds]
        return dict(_screen(directory,data["checkpoint"],days,histories.__getitem__,emit),
                    bundle_sha256=inputs["bundle_sha256"])
    require(set(source)=={"database","quality"},"Expected a database and matching quality report")
    quality = world_quality.read_snapshot(source["quality"])["report"]
    require(quality["report_version"] == world_quality.VERSION and quality["research_authorized"] is False,
            "Unsupported quality report")
    with duckdb.connect(str(source["database"]),read_only=True,config=clean.CONFIG) as db:
        db.begin()
        checkpoint = dates.verified_checkpoint(db,quality)
        lineage,_ = world_quality.receipt_lineage(db,through=checkpoint["responses"])
        require(lineage == quality["checkpoint"]["receipt_lineage_sha256"],"Different receipt history")
        checkpoint["receipt_lineage_sha256"] = lineage
        directory = _directory(db,days)
        applied,skipped = dates.reviewed_histories(db,codes={item["code"] for item in directory})
        rules = {r["code"]:r for r in applied}
        stale = {r["code"]:r["reason"] for r in skipped}

        def load(code):
            if code in stale:
                raise clean.UnusableHistory("US:"+code, "Reviewed history changed: "+stale[code])
            identity = clean.instrument(db,"US",code)
            if sum(r["source_rows"] for r in identity["receipts"]) > clean.MAX_SOURCE_ROWS:
                raise clean.UnusableHistory("US:"+code,"History exceeds per-instrument row limit")
            history = clean.history(db,identity,rules.get(code),apply_rules=True,version=clean.VERSION)
            return json.loads(json_bytes(history))

        return _screen(directory,checkpoint,days,load,emit)
