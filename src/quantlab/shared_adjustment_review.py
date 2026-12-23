"""Compare frozen daily breaches to diagnostic cash conventions. Never alter eligibility."""
import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, localcontext
import json
from pathlib import Path

import duckdb

from quantlab import action_conflict_batches as batches, archive_matrix, explore_eligibility
from quantlab import explore, explore_inputs, explore_studio, world_clean_dataset as clean, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def closed_weekday(start, end):
    day = date.fromisoformat(start) + timedelta(days=1)
    last = date.fromisoformat(end)
    while day < last:
        if day.weekday() < 5:
            return True
        day += timedelta(days=1)
    return False


def inspect(terms, expected=None):
    """Test whole paths, including dates outside the clusters. No selecting a model per breach."""
    require(len(terms)>=2 and [r["date"] for r in terms] == explore.sessions_for(
        date.fromisoformat(terms[0]["date"]), date.fromisoformat(terms[-1]["date"])),
        "Expected continuous sessions before inferring a closure")
    paths = {k:Decimal(1) for k in ("prior", "current", "after_closure")}
    worst = dict.fromkeys(paths, Decimal(0))
    peak = dict(worst)
    first = terms[0]
    anchor = Decimal(first["adjusted_close"])
    require(anchor>0 and Decimal(first["close"])>0, "Invalid opening prices")
    breaches = {}
    cash_tests = Counter()
    with localcontext() as ctx:
        ctx.prec = 45
        for i, (prev, row) in enumerate(zip(terms,terms[1:]),1):
            day = row["date"]
            price, adjusted, cash, split = (Decimal(row[k]) for k in
                ("close","adjusted_close","cash","split"))
            require(split>0 and adjusted>0, "Invalid adjusted price or split")
            prior = Decimal(prev["close"])/split
            require(0 <= cash < min(price,prior) and not (cash and split != 1),
                    "Invalid diagnostic share basis")
            observed = adjusted / Decimal(prev["adjusted_close"])
            raw = price/prior
            reinvested = (price+cash)/prior
            backward = price/(prior-cash)
            current = raw/(1-cash/price)
            closure = bool(cash) and closed_weekday(prev["date"],day)
            for name, growth in (("prior",backward), ("current",current),
                                 ("after_closure",current if closure else backward)):
                paths[name] *= growth
                worst[name] = max(worst[name],abs(paths[name]-adjusted/anchor)*10000)
                peak[name] = max(peak[name],abs(observed-growth)*10000)
            fit = abs(observed-current)*10000 <= 1
            if cash:
                group = "closure" if closure else "other"
                cash_tests[group] += 1
                cash_tests[group+"_current_fit"] += int(fit)
                cash_tests[group+"_prior_fit"] += int(abs(observed-backward)*10000 <= 1)
            err = min(abs(observed-reinvested),abs(observed-backward))*10000
            if err <= 1:
                continue
            kind = "cash_date" if cash else "split_date" if split != 1 else "no_recorded_action"
            # Require both raw and adjusted ratios to be checked over the same span.
            reversal = False
            if not cash and split == 1 and i+1 < len(terms):
                nxt = terms[i+1]
                if Decimal(nxt["cash"]) == 0 and Decimal(nxt["split"]) == 1:
                    reversal = abs(Decimal(nxt["adjusted_close"])/Decimal(prev["adjusted_close"])
                                   - Decimal(nxt["close"])/prior)*10000 <= 1
            breaches[day] = dict(kind=kind, residual_bp=float(err), after_closure=closure,
                current_close_fit=fit, flat_adjusted=observed==1, flat_raw=raw==1,
                reverses_next_session=reversal)
    if expected is not None:
        require({d:v["kind"] for d,v in breaches.items()} == expected, "Daily conflicts changed")
    return dict(breaches=breaches, cash_tests=cash_tests,
                models={k:dict(daily_max_bp=float(peak[k]), path_max_bp=float(worst[k]),
                               passes=max(peak[k],worst[k])<=1) for k in paths})


def summarize(results):
    days = defaultdict(list)
    tests = Counter()
    fits = Counter()
    for code, item in results.items():
        tests.update(item["cash_tests"])
        for model, metrics in item["models"].items():
            fits[model] += int(metrics["passes"])
        for day, info in item["breaches"].items():
            days[day].append(info)
    grouped = []
    for day, entries in sorted(days.items(),key=lambda x:(-len(x[1]),x[0])):
        if len(entries) < 2:
            continue
        grouped.append(dict(day=day, count=len(entries), kinds=Counter(r["kind"] for r in entries),
                            max_residual_bp=max(r["residual_bp"] for r in entries),
                            **{k:sum(r[k] for r in entries) for k in ("after_closure","current_close_fit",
                                "flat_adjusted","flat_raw","reverses_next_session")}))
    return dict(histories=len(results), full_path_fits=fits, all_cash_tests=tests,
                shared_dates=len(grouped), shared_breaches=sum(r["count"] for r in grouped),
                shared_histories=sum(any(len(days[d])>1 for d in i["breaches"]) for i in results.values()),
                clusters=grouped)


def review(root, report_file, sha, source):
    raw = explore_inputs._read(report_file, 32<<20)
    require(digest(raw)==sha,"Unexpected adjustment report")
    report = json.loads(raw)
    packet, _ = archive_matrix._load(root/"archive-matrices",report["matrix"])
    require(report["schema"]==2 and report["research_authorized"] is False
            and packet["research_authorized"] is False and packet["source"]==report["source"]
            and report["window"]==packet["window"] and "database" in source
            and batches.summarize(report["cases"])==report["summary"], "Different scope")
    cases = {r["code"]:r for r in report["cases"]}
    require(set(cases)=={r["code"] for r in packet["instruments"]
                         if r["state"]=="BLOCKED" and r["action_review"]}, "Different queue")
    results = {}
    with archive_matrix._snapshot(source) as snapshot:
        require(archive_matrix._identity(snapshot)==packet["source"], "Different checkpoint")
        with duckdb.connect(str(snapshot["database"]),read_only=True,config=clean.CONFIG) as db:
            db.begin()
            reviews, stale = world_trade_dates.reviewed_histories(db,codes=set(cases))
            require(not stale, "Stale review")
            rules = {row["code"]:row for row in reviews}
            for code, case in cases.items():
                identity = clean.instrument(db,"US",code)
                require(sum(r["source_rows"] for r in identity["receipts"]) <= clean.MAX_SOURCE_ROWS,
                        "History exceeds limit")
                raw = clean.history(db,identity,rules.get(code),apply_rules=True,version=clean.VERSION)
                status, terms = explore_eligibility.assess(json.loads(json_bytes(raw)),packet["days"])
                if case["batch"] in ("share_basis","unresolved_terms"):
                    require(not terms and status["blockers"] and status["blockers"]==case["reasons"]
                            and not case["daily_breaches"], "Different unresolved action evidence")
                    continue
                require(not status["blockers"] and [t["date"] for t in terms]==packet["days"],"Invalid history")
                results[code] = inspect(terms,case["daily_breaches"])
        require(archive_matrix._identity(snapshot)==packet["source"], "Changed archive checkpoint")
    summary = summarize(results)
    require(summary["shared_dates"]==report["summary"]["shared_breach_dates"], "Different shared dates")
    return dict(schema=1,matrix=report["matrix"],report_sha256=sha,summary=summary,
                unresolved=len(cases)-len(results),details=results,research_authorized=False,
                corrections_approved=0)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--details",action="store_true")
    args = parser.parse_args()
    root = explore_studio.DEFAULT_ROOT
    result = review(root,args.report,args.sha256,explore_studio.Studio(root).source)
    if not args.details:
        del result["details"]
    print(json.dumps(result,sort_keys=True))
