"""Score-free, single-checkpoint US ETF qualification for broad exploratory panels."""
from collections import Counter
from datetime import date
from decimal import Context, Decimal, localcontext
import json
import re

import duckdb

from quantlab import explore, explore_inputs, world_clean_dataset as clean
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
                   any_value(currency) AS currency, any_value(venue) AS venue, any_value(name) AS name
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


# Discovery labels only. The directory has no exposure taxonomy, and a fund
# name alone is insufficient evidence for automatically assigning exposure.
_EXPOSURES = {
    "US equity": "SPY QQQ QQQM VTI VOO IVV IWM DIA RSP VUG VTV SCHD XLK XLF XLY XLP XLU XLC XLI XLE XLB XLV",
    "International equity": "EFA EEM VXUS VEA VWO IEFA IEMG ACWX SCHF",
    "Global equity": "VT ACWI",
    "Fixed income": "TLT IEF SHY BND LQD AGG HYG TIP BNDX EMB IAGG VCIT VCSH EDV",
    "Treasury bills": "BIL SGOV SHV TBIL",
    "Commodities": "GLD IAU SLV DBC PDBC USO",
    "Real estate": "VNQ XLRE IYR VNQI",
}
_CLASS = {ticker:group for group,names in _EXPOSURES.items() for ticker in names.split()}


def _screen(directory, checkpoint, days, load, emit):
    require(len({i["code"] for i in directory}) == len(directory), "Duplicate ETF addresses")
    for item in directory:
        item["isin"] = (item["isin"] or "").strip().upper()
    counts = Counter(item["isin"] for item in directory if item["identities"] == 1)
    records = []
    for item in sorted(directory,key=lambda i:i["code"]):
        code = item["code"]
        row = dict(code=code,venue=item["venue"] or "",state="BLOCKED",reasons=[],warnings=[])
        row["name"] = item.get("name") or ""
        row["asset_class"] = _CLASS.get(code,"Unknown") if item["identities"] == 1 else "Unknown"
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
        bars = {bar["session"]:bar for bar in history["prices"]}
        with localcontext(Context(prec=80)):
            for observation in panel[code]:
                bar = bars[observation["date"]]
                observation["dollar_volume"] = str(Decimal(str(bar["close_price"])) * Decimal(str(bar["volume"])))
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
