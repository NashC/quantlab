"""Recheck P32 from account marks, without the log-return sampling engine."""

from random import Random

import numpy as np

from quantlab.historian import require


def distribution(marks, sample):
    # Ratios of successive balances, excluding the original entry.
    ratios = marks[2:] / marks[1:-1]
    n = len(ratios)
    rng = Random(3201)
    losses = []
    for _ in range(40):
        # 50 paths per batch. Pad once for blocks that cross the endpoint.
        starts = [rng.randrange(n) for _ in range(50 * ((n + 125) // 126))]
        blocks = np.lib.stride_tricks.sliding_window_view(np.tile(ratios, 2), 126)
        holding = blocks[starts].reshape(50, -1)[:, :n]
        values = np.empty((50, n + 2))
        values[:, :2] = marks[:2]
        values[:, 2:] = marks[1] * holding.cumprod(axis=1)
        losses.extend(1 - (values / np.maximum.accumulate(values, axis=1)).min(axis=1))
    ordered = sorted(round(float(v), 12) for v in losses)
    for name, index, weight in (("median", 999, .5), ("p95", 1899, .05)):
        value = ordered[index] * (1-weight) + ordered[index+1] * weight
        require(abs(value - float(sample[name])) < 2e-12, "P32 quantile mismatch")
    for level in (10, 20, 30, 40):
        count = sum(v >= level / 100 for v in ordered)
        require(count / 2000 == float(sample["frequencies"][str(level)]), "P32 threshold mismatch")


def check(days, balances, account, sample):
    marks = np.array([10000., *map(float, balances)])
    labels = ["initial_cash", *days]
    episodes = account["episodes"]
    highs = np.flatnonzero(marks == np.maximum.accumulate(marks))
    lengths = np.diff(np.append(highs, len(marks))) - 1
    require(lengths.sum() == episodes["underwater_sessions"] and lengths[-1] == episodes["open_sessions"]
            and lengths.max() == episodes["longest"]["underwater_sessions"], "P32 duration mismatch")
    windows = [(0, len(days), episodes["deepest"])]
    for event in account["crises"]:
        left, right = days.index(event["start"]), days.index(event["through"]) + 1
        require(abs(marks[right]/marks[left]-1-float(event["total_return"])) < 1e-12, "P32 crisis return")
        windows.append((left, right, event))
    for left, right, event in windows:
        values = marks[left:right+1]
        peaks = np.maximum.accumulate(values)
        losses = 1 - values/peaks
        trough = int(losses.argmax())
        recovered = np.flatnonzero(marks[left+trough+1:] >= peaks[trough])
        day = labels[left+trough+1+recovered[0]] if recovered.size and trough else None
        require(abs(losses[trough]-float(event["max_drawdown"])) < 1e-12
                and event["trough"] == (labels[left+trough] if trough else None)
                and event["recovery"] == day, "P32 peak loss or recovery mismatch")
    distribution(marks, sample)
