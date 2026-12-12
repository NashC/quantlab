"""Predeclared historical checks. All decision thresholds use unrounded fractions."""

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal as D, localcontext

import numpy as np

from quantlab.contracts import Portfolio, Stage
from quantlab.evaluate import evaluate
from quantlab.report import _exit_cycles

TREND, SPY, MIX = Portfolio
LIMIT = D("0.02")


def episodes(days, paths):
    """Index zero is pre-fee cash. Keep the latest peak and first minimum."""
    spy = paths[SPY]
    peak = trough = 0
    events = []
    for i in range(1, len(spy)):
        if spy[i] < spy[trough]:
            trough = i
        recovered = spy[i] >= spy[peak]
        if not recovered and i < len(spy) - 1:
            continue
        if spy[trough] <= D("0.9") * spy[peak]:
            losses = {p: 1 - w[trough] / w[peak] for p, w in paths.items()}
            gains = {p: w[i] / w[trough] - 1 for p, w in paths.items()}
            events.append({
                "peak": days[peak], "trough": days[trough], "recovery": days[i] if recovered else None,
                "loss": losses, "relief": losses[SPY] - losses[TREND],
                "recovered_gain" if recovered else "open_rebound": gains,
                "missed_rebound": {p: gains[p] - gains[TREND] for p in (SPY, MIX)},
            })
        peak = trough = i
    return events


def attribution(rows, bars):
    trend, spy = rows[TREND], rows[SPY]
    prices = {(b.session, b.symbol): b.adjusted_close for b in bars}
    weights = [r.spy_weight_for_interval for r in trend[1:]]
    mean = sum(weights) / len(weights)
    spread = []
    for a, b in zip(trend, trend[1:]):
        equity = prices[b.session, "SPY"] / prices[a.session, "SPY"]
        bills = prices[b.session, "BIL"] / prices[a.session, "BIL"]
        spread.append((equity / bills).ln())
    exposure = (mean - 1) * sum(spread)
    timing = sum((z - mean) * g for z, g in zip(weights, spread, strict=True))
    costs = sum(
        ((t.wealth_after_fees_usd / t.wealth_before_fees_usd) /
         (s.wealth_after_fees_usd / s.wealth_before_fees_usd)).ln()
        for t, s in zip(trend, spy, strict=True)
    )
    actual = (trend[-1].wealth_after_fees_usd / spy[-1].wealth_after_fees_usd).ln()
    if abs(exposure + timing + costs - actual) > D("1e-35"):
        raise ValueError("Log attribution failed to reconcile")
    return dict(less_equity=exposure, timing=timing, trading_costs=costs, relative_log_growth=actual)


def uncertainty(paths, elapsed):
    # Pre-fee cash and initial investment stay outside the paired resampling.
    wealth = np.array([paths[p] for p in Portfolio], dtype=np.float64)
    factors = wealth[:, 2:] / wealth[:, 1:-1]
    n = factors.shape[1]
    entry = (wealth[:, :2] / wealth[:, :1])[:, None, :]
    intervals = {}
    for length in (126, 252):
        rng = np.random.Generator(np.random.PCG64(1729))
        starts = rng.integers(n, size=(2000, (n + length - 1) // length))
        samples = []
        for batch in np.split(starts, 40):
            idx = ((batch[:, :, None] + np.arange(length)) % n).reshape(len(batch), -1)[:, :n]
            w = np.empty((3, len(batch), n + 2))
            w[:, :, :2] = entry
            w[:, :, 2:] = entry[:, :, 1:] * factors[:, idx].cumprod(axis=2)
            dd = (1 - w / np.maximum.accumulate(w, axis=2)).max(axis=2)
            growth = w[:, :, -1] ** (365.25 / elapsed)
            samples.append(np.stack((dd[1:] - dd[0], growth[1:] - growth[0])))
        bounds = np.percentile(np.concatenate(samples, axis=2), [5, 95], axis=2)
        intervals[str(length)] = {
            p: {"relief": bounds[:, 0, i].tolist(), "cost": bounds[:, 1, i].tolist()}
            for i, p in enumerate((SPY, MIX))
        }
    return intervals


def comparisons(result):
    base, *others = result.summaries
    return {p.portfolio: {"relief": p.max_drawdown - base.max_drawdown, "cost": p.cagr - base.cagr}
            for p in others}


def stress_passes(name, relief, cost):
    """Common SPY thresholds for the evaluator and the archived result view."""
    return relief > 0 and (name not in ("fee", "delay") or cost <= LIMIT)


def verdict(base, events, cycles, stresses, remaining, warnings, *, valid=True):
    if not valid:
        return "invalid", ["Validation failed"]
    spy, mix = base[SPY], base[MIX]
    failures = []
    if spy["cost"] > LIMIT:
        failures.append("Annual growth cost versus SPY exceeds 2 points")
    if mix["cost"] >= 0 and mix["relief"] <= 0:
        failures.append("The passive mix matches or dominates on both measures")
    if events and spy["relief"] <= 0:
        failures.append("No overall drawdown relief despite a qualifying decline")
    if failures:
        return "archive", failures
    if len(events) < 2 or cycles < 2:
        return "inconclusive", ["Fewer than two qualifying declines or completed exit cycles"]
    checks = {
        "SPY relief below 5 points": spy["relief"] >= D("0.05"),
        "Insufficient improvement over the mix": mix["relief"] > 0 and mix["cost"] <= 0,
        "Fewer than two protected episodes": sum(e["relief"] > 0 for e in events) >= 2,
        "No observed recovery": any(e["recovery"] for e in events),
        "Missing or failed stress": set(stresses) == {"180", "220", "fee", "delay"} and all(
            stress_passes(key, **v["comparison"][SPY])
            for key, v in stresses.items()
        ),
        "Excess depends on the best year": remaining is not None and remaining > 0,
        "Unresolved liquidity warnings": not warnings and not any(v.get("warnings") for v in stresses.values()),
    }
    failures = [reason for reason, passed in checks.items() if not passed]
    return ("inconclusive" if failures else "extend_paper"), failures


def stress_tests(dataset, schedule, settings):
    days = [b.session for b in dataset.bars if b.symbol == "SPY"]
    following = dict(zip(days, days[1:]))
    delayed = [replace(d, fill_session=following[d.fill_session]) for d in schedule if d.fill_session in following]
    tests = {
        "180": (schedule, replace(settings, lookback_sessions=180)),
        "220": (schedule, replace(settings, lookback_sessions=220)),
        "fee": (schedule, replace(settings, fee_basis_points_per_leg=D(15))),
        "delay": (delayed, settings),
    }
    results = {}
    for name, (sessions, variant) in tests.items():
        result = evaluate(dataset, sessions, variant, delayed_entry=name == "delay")
        results[name] = dict(first_trade=sessions[0].fill_session, portfolios=result.summaries,
                             comparison=comparisons(result), warnings=result.warnings)
    return results


def drawdown_detail(days, path):
    """Latest peak before the first worst loss, with recovery censored at the last mark."""
    peak = start = trough = 0
    worst = D(0)
    for i, value in enumerate(path):
        if value >= path[peak]:
            peak = i
        loss = 1 - value / path[peak]
        if loss > worst:
            worst, start, trough = loss, peak, i
    if not worst:
        return None
    recovery = next((i for i in range(trough + 1, len(path)) if path[i] >= path[start]), None)
    return dict(peak=days[start], trough=days[trough], loss=worst,
                recovery=days[recovery] if recovery is not None else None,
                days_from_trough=((days[recovery] if recovery is not None else days[-1]) - days[trough]).days)


def diagnose(result, dataset, schedule, settings):
    with localcontext(prec=50):
        rows = {p: [r for r in result.ledger if r.portfolio == p] for p in Portfolio}
        paths = {p: [settings.starting_cash_usd] + [r.wealth_after_fees_usd for r in rows[p]] for p in Portfolio}
        days = ["initial_cash"] + [r.session for r in rows[TREND]]
        events = episodes(days, paths)
        annual = defaultdict(D)
        for i, day in enumerate(days[1:], 1):
            relative = (paths[TREND][i] / paths[TREND][i-1]) / (paths[MIX][i] / paths[MIX][i-1])
            annual[str(day.year)] += relative.ln()
        best = max(annual, key=annual.get)
        remaining = sum(v for y, v in annual.items() if y != best)
        stresses = stress_tests(dataset, schedule, settings)
        cycles = _exit_cycles(rows[TREND])["completed_count"]
        base = comparisons(result)
        disposition, reasons = verdict(base, events, cycles, stresses, remaining, result.warnings)
        return dict(
            snapshot_sha256=result.snapshot_sha256, stage=result.stage, data_kind=result.data_kind,
            drawdowns={p: drawdown_detail(days, paths[p]) for p in Portfolio},
            exposure={p: sum(row.spy_weight_for_interval for row in rows[p][1:]) / (len(rows[p]) - 1)
                      for p in Portfolio},
            episodes=events, cycles=cycles, worst_missed_rebound={
                p: max((e["missed_rebound"][p] for e in events), default=None) for p in (SPY, MIX)
            }, attribution=attribution(rows, dataset.bars), annual_log_excess_vs_mix=annual,
            removed_year=best, remaining_log_excess=remaining, base=base, stresses=stresses,
            paired_intervals=uncertainty(paths, (days[-1] - days[1]).days),
            disposition=disposition if result.stage == Stage.FROZEN_HISTORICAL else "exploratory",
            screen=disposition, reasons=reasons,
        )


def points(value):
    return f"{value * 100:+.2f} pp"


def render_checks(info):
    label = "Exploratory screen only" if info["disposition"] == "exploratory" else "Frozen screen pending replay"
    lines = [
        "", f"## {label} · {info['screen']}", "", *[f"- {x}" for x in info["reasons"]],
        "", "The weekly rule aims to soften declines without giving up too much growth. "
        "Extension requires at least 5 points of drawdown relief and at most 2 points of annual growth "
        "cost versus SPY, a smaller drawdown and no growth sacrifice versus the passive mix, "
        "and successful episode, stress, concentration and liquidity checks.",
        "", "## Exposure and recovery from each portfolio’s worst drawdown", "",
        "| Portfolio | Average SPY weight | Peak | Trough | Recovery | Days since trough |",
        "|---|---:|---|---|---|---:|",
    ]
    for p, detail in info["drawdowns"].items():
        prefix = f"| {p} | {info['exposure'][p]:.1%} |"
        if detail is None:
            lines.append(prefix + " — | — | — | — |")
        else:
            lines.append(prefix + f" {detail['peak']} | {detail['trough']} | {detail['recovery'] or 'Open'} | "
                         f"{detail['days_from_trough']} |")
    lines += [
        "", "Days run from the trough to recovery or the last mark for open drawdowns.",
        "", "## Common SPY declines",
        "", f"{len(info['episodes'])} distinct SPY declines of at least 10% and {info['cycles']} completed exit cycles.",
        "", "| Peak | Trough | Recovery | SPY loss | Trend loss | Mix loss | Relief |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for e in info["episodes"]:
        losses = e["loss"]
        lines.append(f"| {e['peak']} | {e['trough']} | {e['recovery'] or 'Open'} | {losses[SPY]:.2%} | "
                     f"{losses[TREND]:.2%} | {losses[MIX]:.2%} | {points(e['relief'])} |")
    if info["episodes"]:
        lines += ["", "Rebounds use the same SPY trough and recovery dates for all three portfolios. "
                  "Open declines show gains only through the last mark.", "",
                  "| From trough | Through | SPY gain | Trend gain | Mix gain |",
                  "|---|---|---:|---:|---:|"]
        for e in info["episodes"]:
            gains = e["recovered_gain"] if e["recovery"] else e["open_rebound"]
            lines.append(f"| {e['trough']} | {e['recovery'] or 'Last mark'} | {gains[SPY]:+.2%} | "
                         f"{gains[TREND]:+.2%} | {gains[MIX]:+.2%} |")
        for control in (SPY, MIX):
            event = max(info["episodes"], key=lambda e: e["missed_rebound"][control])
            lines.append(f"\nLargest rebound gap ({control} minus trend) was "
                         f"{points(info['worst_missed_rebound'][control])} from {event['trough']} "
                         f"through {event['recovery'] or 'the last mark'}.")
    a = info["attribution"]
    lines += [
        "", f"Log growth relative to SPY {a['relative_log_growth']:+.5f} = exposure {a['less_equity']:+.5f} "
        f"+ timing {a['timing']:+.5f} + fees {a['trading_costs']:+.5f}.",
        f"Log excess versus the mix after removing {info['removed_year']} was {info['remaining_log_excess']:+.5f}.",
        "", "## One change at a time", "",
        "| Variant | SPY relief | SPY cost | Mix relief | Mix cost | Warnings |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, v in info["stresses"].items():
        c = v["comparison"]
        title = {"fee": "15 bp per leg", "delay": "Second close"}.get(name, name + " sessions")
        lines.append(f"| {title} | {points(c[SPY]['relief'])} | {points(c[SPY]['cost'])} | "
                     f"{points(c[MIX]['relief'])} | {points(c[MIX]['cost'])} | {len(v['warnings'])} |")
    lines += ["", "## Paired path sensitivity", "",
              "5th–95th percentiles across 2,000 circular resamples per block size. "
              "Block joins break position continuity. These ranges cannot establish odds of success.", ""]
    for block, controls in info["paired_intervals"].items():
        for p, c in controls.items():
            lines.append(f"- {block} sessions vs {p} · relief {points(c['relief'][0])} to {points(c['relief'][1])}, "
                         f"growth cost {points(c['cost'][0])} to {points(c['cost'][1])}")
    return ("\n".join(lines) + "\n").encode()
