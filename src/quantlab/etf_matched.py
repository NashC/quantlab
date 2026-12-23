"""Offline, fixed-design comparison of cash, replacement and asset diversification."""
import numpy as np

from quantlab import (archive_engine, archive_matrix, archive_strategy, etf_cash_match,
                      etf_exposures, etf_groups, etf_lab, etf_limits, etf_replace,
                      explore_studio, rotation_dates)
from quantlab.codec import json_bytes
from quantlab.historian import require

TEN_YEAR = "a510047f0ba9b6513770bee55cd151cac4706b4b74152a0ced9886998425beab"
LIMITS = dict(asset_cap=40, flagged_cap=10, correlation=90)
FLAG_ONLY = dict(asset_cap=100, flagged_cap=10, correlation=0)
TOP = 20


def study(packet, returns, volume, spy, start):
    names, days = packet["symbols"], packet["days"]
    settings = dict(packet["window"], ranking="momentum", allocation="equal",
                    top_n=TOP, lookback=252, frequency="monthly", delay=1, fee_bp=5,
                    benchmark="SPY", min_dollar_volume=0, cash_pct=0, cap_pct=100,
                    positive=False, max_volatility=0, max_drawdown=0, sma=0)
    archive_engine._validate(days, names, returns, settings, volume)
    meta = {item["code"]:item for item in packet["instruments"]}
    tags = [etf_exposures.classify(meta[s]) for s in names]
    first = days.index(start)
    schedules = {key:[] for key in ("original", "limited", "flag_only", "replacement", "diversified")}
    decisions = []

    def record(history, target, picked, decision, fill):
        offset = days.index(fill)-first
        require(days[first+offset-1] == decision, "Incorrect decision lag")
        order = np.argsort(-archive_engine._scores(history, "momentum").round(12), kind="stable")
        require(np.array_equal(np.sort(order[:TOP]), np.sort(picked)), "Rank order differs from Lab")
        sample = history[:,order]
        labels = [tags[i] for i in order]
        limited = etf_limits.constrain(sample, target[order], labels, LIMITS)
        flagged = etf_limits.constrain(sample, target[order], labels, FLAG_ONLY)
        replaced = etf_replace.select(sample, labels, TOP, LIMITS)
        spread = etf_groups.diversify(sample, labels, TOP, LIMITS)
        entry = dict(signal=decision, fill=fill, diagnostics={})
        for key, weights in (("original", target[order]), ("limited", limited),
                             ("flag_only", flagged), ("replacement", replaced), ("diversified", spread)):
            require(weights.shape == target.shape and np.isfinite(weights).all()
                    and (weights >= 0).all(), "Invalid ETF weights")
            total = float(weights.sum())
            if key in ("replacement", "diversified"):
                require(np.all((weights == 0) | (weights == 1/TOP)), "Invalid replacement slot")
            entry["diagnostics"][key] = dict(
                cash=max(0., 1-total), replacements=int(np.count_nonzero(weights[TOP:])),
                held=int(np.count_nonzero(weights)),
                asset_classes=len({labels[j]["asset"] for j in np.flatnonzero(weights)
                                   if labels[j]["asset"] != "Unknown"}))
            require(0 <= total <= 1+1e-12, "Invalid allocation")
            if key != "original":
                held = np.flatnonzero(weights)
                checked = etf_limits.constrain(sample[:,held], weights[held],
                                               [labels[i] for i in held], FLAG_ONLY if key == "flag_only" else LIMITS) if len(held) else []
                require(np.allclose(checked, weights[held], atol=1e-12, rtol=0), "Limit breached")
            full = np.zeros(len(names))
            full[order] = weights / total if total else target[order]
            schedules[key].append((offset, full, min(1., total)))
            entry[key] = {names[order[j]]:float(weights[j]) for j in np.flatnonzero(weights)}
        decisions.append(entry)
        out = np.zeros(len(names))
        out[order] = limited
        return out

    def simulate(adjust=None):
        return archive_strategy.simulate(days, names, returns, settings, volume, spy,
                                         window=(start,days[-1]), adjust=adjust)
    base = simulate()
    capped = simulate(record)
    require(len(decisions) == base["fills"], "Incomplete decision history")
    results = {}
    for key, schedule in schedules.items():
        result = etf_cash_match.match(base["days"], returns[first:], schedule, settings["fee_bp"])
        if key in ("original", "limited"):
            reference = (base if key == "original" else capped)["accounts"]["strategy"]
            require(all(abs(reference[k]-result[k]) < 1e-7 for k in reference), "Account mismatch")
        result["mean_cash"] = float(np.mean([1-x[2] for x in schedule]))
        diagnostics = [d["diagnostics"][key] for d in decisions]
        result["mean_replacements"] = float(np.mean([d["replacements"] for d in diagnostics]))
        result["mean_known_classes"] = float(np.mean([d["asset_classes"] for d in diagnostics]))
        result["full_fills"] = sum(d["cash"] < 1e-12 for d in diagnostics)
        if key != "original":
            for label, source in (("matched_momentum", returns), ("matched_spy", spy[:,None])):
                matched = [(i, w if label == "matched_momentum" else np.ones(1), fraction)
                           for (i,w,_), (_,_,fraction) in zip(schedules["original"],schedule,strict=True)]
                result[label] = etf_cash_match.match(base["days"], source[first:], matched, settings["fee_bp"])
        results[key] = result
    return dict(start=start, end=days[-1], funds=len(names), settings=settings,
                warnings=packet["publication"]["warnings"], limits=LIMITS, flag_only_limits=FLAG_ONLY,
                spy=base["accounts"]["benchmark"], accounts=results, decisions=decisions)


def run(root):
    folder = archive_matrix._folder(root/"archive-matrices")
    reports = []
    for key, size in ((etf_lab.FROZEN,1163), (TEN_YEAR,611)):
        names = archive_matrix._get(folder,key)["symbols"]
        packet, values, volume, spy = archive_matrix._load(folder,key,names,with_volume=True,benchmark="SPY")
        require(len(names)==size and not packet["creator"]["dirty"] and
                packet["research_authorized"] is False, "Unexpected historical sample")
        for start in sorted({rotation_dates.entry(packet["window"]), "2021-01-04"}):
            reports.append(dict(matrix=key, **study(packet,values,volume,spy,start)))
    return dict(retrospective=True, research_authorized=False, reports=reports)


if __name__ == "__main__":
    print(json_bytes(run(explore_studio.DEFAULT_ROOT)).decode(),end="")
