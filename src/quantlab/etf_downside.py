"""Offline risk sensitivity for the fixed 2021–25 ETF Lab comparison."""
from datetime import date

import numpy as np

from quantlab import archive_matrix, archive_strategy, etf_lab, explore_studio
from quantlab.codec import json_bytes
from quantlab.historian import require

RECEIPT = "017279ce2216f5807ce9c14f70d807577b81a75fbf8b11f52b308600c826f0da"
TARGET = .15
LOOKBACK = 63


def exposure(returns, signal, weights):
    """Project today's proposed basket back through the signal close only."""
    require(signal >= LOOKBACK, "Insufficient risk history")
    sample = returns[signal-LOOKBACK:signal] @ weights
    sigma = float(np.std(sample, ddof=1) * np.sqrt(252))
    require(np.isfinite(sigma), "Invalid risk estimate")
    return 1. if sigma <= TARGET else TARGET / sigma


def account(returns, schedule, last, fee, capped):
    assets = np.zeros(returns.shape[1])
    cash = 10000.
    marks, scales = [], []
    cost = 0.
    for i, (signal, fill, weights) in enumerate(schedule):
        require(fill == signal+1 and fill <= last, "Expected next-close execution")
        scale = exposure(returns, signal, weights) if capped else 1.
        scales.append(scale)
        assets, cash, _, paid, _ = archive_strategy._fill(assets, cash, weights*scale, fee)
        cost += paid
        marks.append(float(assets.sum()) + cash)
        # Mark the next execution date only after its orders have settled.
        end = schedule[i+1][1] if i+1 < len(schedule) else last
        for j in range(fill, end):
            assets *= 1 + returns[j]
            if j+1 < end or i+1 == len(schedule):
                marks.append(float(assets.sum()) + cash)
    return np.array(marks), cost, scales


def metrics(days, marks):
    require(len(days) == len(marks) and np.all(np.isfinite(marks)) and marks.min() > 0,
            "Incomplete account")
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days
    draw = 1 - marks / np.maximum(10000., np.maximum.accumulate(marks))
    trough = int(draw.argmax())
    return dict(ending=float(marks[-1]), cagr=float((marks[-1]/10000.)**(365.25/elapsed)-1),
                volatility=float(np.std(np.diff(marks)/marks[:-1], ddof=1)*np.sqrt(252)),
                drawdown=float(draw[trough]), trough=days[trough] if draw[trough] else None)


def replay(root):
    saved = archive_matrix._get(archive_matrix._folder(root/"etf-experiments"), RECEIPT)
    plan = saved["plan"]
    names, spec = plan["symbols"], plan["settings"]
    require(plan["matrix"] == etf_lab.FROZEN and len(names) == 1163, "Unexpected sample")
    packet, returns, volume, spy = archive_matrix._load(
        archive_matrix._folder(root/"archive-matrices"), plan["matrix"], names,
        with_volume=True, benchmark="SPY")
    days = packet["days"]
    base = archive_strategy.simulate(days, names, returns, spec, volume, spy,
                                     window=(plan["start"], plan["end"]))
    require(json_bytes(base) == json_bytes(saved["result"]) and base["detail_stride"] == 1,
            "Original experiment did not replay completely")
    return plan, packet, returns, base


def compare(root):
    plan, packet, returns, base = replay(root)
    names, spec, days = plan["symbols"], plan["settings"], packet["days"]
    index = {s:i for i,s in enumerate(names)}
    schedules = {key:[] for key in ("strategy", "reset", "benchmark")}
    for row in base["rebalances"]:
        momentum = np.zeros(len(names))
        for p in row["positions"]:
            momentum[index[p["symbol"]]] = p["weight"]
        market = np.zeros(len(names))
        market[index["SPY"]] = 1.
        equal = np.full(len(names), 1/len(names))
        for label, weights in zip(schedules, (momentum, equal, market), strict=True):
            schedules[label].append((days.index(row["decision"]), days.index(row["fill"]), weights))
    results = []
    for label, schedule in schedules.items():
        for capped in (False, True):
            marks, cost, scales = account(returns, schedule, days.index(plan["end"]),
                                          spec["fee_bp"]/10000, capped)
            if not capped:
                require(np.allclose(marks, base["wealth"][label], rtol=1e-11, atol=1e-8)
                        and abs(cost-base["accounts"][label]["cost"]) < 1e-8,
                        "Unscaled control differs from original")
            results.append(dict(account=label, target=TARGET if capped else None, fees=cost,
                                reduced_fills=sum(s < 1 for s in scales),
                                **metrics(base["days"], marks)))
    return dict(receipt=RECEIPT, matrix=plan["matrix"], lookback=LOOKBACK, fills=base["fills"],
                retrospective=True, research_authorized=False, results=results)


if __name__ == "__main__":
    print(json_bytes(compare(explore_studio.DEFAULT_ROOT)).decode(), end="")
