"""Read-only Toronto ETF evidence pilot. No portfolio authorization or currency conversion."""
import json
from datetime import date
from fractions import Fraction

import exchange_calendars

from quantlab import explore_eligibility, explore_returns, world_clean_dataset as clean
from quantlab import world_quality, world_trade_dates, world_venue_calendar
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.history_sources import _number
from quantlab.research_engine import _date


# BlackRock 2025 Canadian fund distribution characteristics, page 16.
ISSUER_URL = "https://www.blackrock.com/ca/investors/en/literature/tax-information/distribution-characteristics-2025-q4-en-ca.pdf#page=16"
CASH = {"2025-02-25":"0.275", "2025-05-22":"0.272",
        "2025-08-26":"0.278", "2025-11-19":"0.300"}


def sessions():
    cal = exchange_calendars.get_calendar("XTSE", start=date(2024,12,1), end=date(2025,12,31))
    days = [d.date().isoformat() for d in cal.sessions]
    first = next(i for i,d in enumerate(days) if d.startswith("2025"))
    require(first > 0 and days[-1].startswith("2025-12"), "Incomplete Toronto calendar")
    return days[first-1:]


def _adjustments(prices, days, cash):
    """No split events are admitted. Test one convention throughout, before rounding."""
    levels = dict(reinvested=Fraction(1), backward=Fraction(1))
    daily = dict.fromkeys(levels, Fraction(0))
    path = daily.copy()
    initial = Fraction(prices[days[0]]["adjusted_close"])
    for prev, day in zip(days, days[1:]):
        close = Fraction(prices[day]["close"])
        prior = Fraction(prices[prev]["close"])
        adjusted = Fraction(prices[day]["adjusted_close"])
        observed = adjusted/Fraction(prices[prev]["adjusted_close"])
        amount = Fraction(cash.get(day, "0"))
        require(amount < prior, "Cash exceeds prior CAD close")
        for key, factor in (("reinvested", (close+amount)/prior), ("backward", close/(prior-amount))):
            levels[key] *= factor
            daily[key] = max(daily[key], 10000*abs(factor-observed))
            path[key] = max(path[key], 10000*abs(levels[key]-adjusted/initial))
    fit = [k for k in levels if daily[k] <= explore_returns.DAILY_LIMIT_BP
           and path[k] <= explore_returns.PATH_LIMIT_BP]
    return dict(intervals=len(days)-1, matching_conventions=fit,
                maximum_daily_bp={k:float(v) for k,v in daily.items()},
                maximum_path_bp={k:float(v) for k,v in path.items()})


def assess(history):
    days = sessions()
    start, end = days[0], days[-1]
    report = dict(address="TO:XIU", quote="CAD", calendar="XTSE",
                  calendar_version=exchange_calendars.__version__, anchor=start, through=end,
                  expected_sessions=len(days), blockers=[], warnings=[], actions=[],
                  research_authorized=False, performance_enabled=False)
    reasons = report["blockers"]
    listing = history["listing"]
    if (history["market"], history["code"], listing["venue"], listing["currency"],
        listing["isin"], listing["asset_class"], listing["population"]) != (
            "TO", "XIU", "TO", "CAD", world_venue_calendar.IDENTITIES["TO","XIU"], "ETF", "active"):
        reasons.append("Unexpected Toronto identity, quote or population")
    if history["screen_status"] != "SCREENED" or history["rejected_rows"] or history["exclusions"]:
        reasons.append("Require screened, unmodified history with no rejected records")
    for finding in history["source_findings"]:
        if finding["severity"] != "INFO" or finding["reason"] == "directory_pending":
            reasons.append(finding["reason"])
        else:
            report["warnings"].append(finding["reason"])
    for kind,field in (("eod","prices"),("div","distributions"),("splits","splits")):
        receipts = [r for r in history["receipts"] if r["kind"] == kind]
        if (len(receipts) != 1 or receipts[0]["source_rows"] != len(history[field])
                or receipts[0]["intake_state"] not in ("STORED","REVIEW")):
            reasons.append("Incomplete response for "+kind)
        elif receipts[0]["intake_state"] == "REVIEW":
            report["warnings"].append("Review full-history "+kind+" intake")
    prices = explore_eligibility._prices(history,set(days),start,end,report)
    cash = {}
    for field in ("distributions","splits"):
        for item in history[field]:
            day = item.get("ex_date")
            try:
                _date(day)
            except ValueError:
                reasons.append("Unassignable "+field+" date")
                continue
            if not start < day <= end:
                continue
            if field == "splits":
                reasons.append(day+" split requires independent share-basis review")
                continue
            if day in cash or day not in prices or item["currency"] != "CAD":
                reasons.append(day+" duplicate, off-calendar or non-CAD payment")
                continue
            try:
                cash[day] = _number(item["original_amount"])
            except (ValueError, ArithmeticError):
                reasons.append(day+" invalid CAD payment")
                continue
            report["actions"].append(dict(ex_date=day,cad_per_share=cash[day]))
    if not reasons:
        try:
            audit = report["adjustment_check"] = _adjustments(prices,days,cash)
            if not audit["matching_conventions"]:
                reasons.append("No single adjustment convention explains all daily and path returns")
            elif "reinvested" not in audit["matching_conventions"]:
                report["warnings"].append("Only backward discounting matches the complete path")
        except ValueError as exc:
            reasons.append(str(exc))
    report["local_checks"] = "BLOCKED" if reasons else "XTSE_SOURCE_CHECKS_PASSED"
    cash_match = (not reasons and cash.keys() == CASH.keys()
                  and all(Fraction(cash[d]) == Fraction(v) for d,v in CASH.items()))
    report["price_and_cash_checks"] = "PASSED" if cash_match else "BLOCKED"
    report["issuer_cash"] = dict(source=ISSUER_URL, verified=cash_match, expected_cad=CASH.copy())
    report["studio_qualification"] = "BLOCKED"
    report["studio_blockers"] = ["The existing execution engine requires XNYS sessions and USD quotes"]
    report["cad_remaining"] = reasons + report["studio_blockers"] + [
        "Confirm listing continuity and XTSE exceptions with independent evidence",
        "Verify the no-split interval independently",
        *([] if cash_match else ["Reconcile XIU cash payments with issuer evidence"]),
        "Validate CAD execution and the foreign portfolio calendar before scoring"]
    report["usd_remaining"] = report["cad_remaining"] + [
        "Verify timestamped CAD-to-USD rates, holiday alignment and conversion costs"]
    return report


def build(database=world_trade_dates.DEFAULT_DATABASE, snapshot=world_trade_dates.DEFAULT_QUALITY):
    quality = world_quality.read_snapshot(snapshot)["report"]
    require(quality["research_authorized"] is False, "Unexpected quality evidence")
    artifact = clean.build(database,quality,["TO:XIU"],apply_rules=False)
    body = artifact["body"]
    require(body["research_authorized"] is False and artifact["sha256"] == digest(json_bytes(body)),
            "Changed Toronto dataset")
    history, = json.loads(json_bytes(body))["histories"]
    return dict(assess(history), checkpoint=body["checkpoint"], dataset_sha256=artifact["sha256"])


if __name__ == "__main__":
    print(json.dumps(build(), sort_keys=True, allow_nan=False))
