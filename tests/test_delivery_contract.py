"""Cross-check the offline report reader against the actual producer without a Pi or vault."""

import subprocess
import sys
import unittest
from datetime import datetime
from itertools import product
from pathlib import Path


class DeliveryContractTests(unittest.TestCase):
    def test_verifier_and_reader_agree_at_both_deadlines(self):
        # The market tools import their own collector modules and change sys.path.
        # Keep those imports out of the rest of the research suite.
        subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve())], check=True)


def replay():
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / name) for name in ("tests", "market", "src")]
    import verify_delivery as verifier
    from quantlab import delivery
    from test_command_center import completed_delivery

    quality = verifier.health.daily_quality
    assert delivery._ROTATION == quality.action_plan.ROTATION
    assert delivery._PRIMARY == {f"{s}-{k}.json" for s, k in quality.universe.PLAN}
    assert delivery._ACTION_CALLS == len(quality.action_plan.KINDS)
    # Standard time and daylight time across an exchange holiday. The daily
    # health checks follow New York time, while the quota deadline stays UTC.
    for dates, hour in ((("2026-01-05", "2026-01-06"), 23), (("2026-07-02", "2026-07-06"), 22)):
        exercise(verifier, delivery, completed_delivery, dates, hour)


def exercise(verifier, delivery, completed_delivery, dates, hour):
    quality = verifier.health.daily_quality
    cutoffs = ("34:59", "35:00", "49:59", "50:00")
    states = set()
    for n, flagged, mode, stamp in product(range(3), (False, True), ("off", "done", "pending", "failed"), cutoffs):
        report = completed_delivery()
        day = dates[max(0, n - 1)]
        at = datetime.fromisoformat(f"{day}T{hour}:{stamp}Z")
        daily, supplements, history = report["daily"][:n], [], {}
        raw = dict(start=dates[0], verified=n, latest=day if n else None, review={}, missed=[], failed=[], incomplete=[])
        actions = dict(start=dates[0], completed={}, failed=[], review={})
        for i, batch in enumerate(daily):
            vintage = dates[i]
            history[f"daily-index/{vintage}.json"] = True
            batch.update(vintage=vintage, previous=dates[0] if i else None, completed=f"{vintage}T{hour}:16:00Z")
            if flagged:
                raw["review"][vintage] = batch["flags"] = ["SPY-eod.json"]
            if mode == "off" or mode == "pending" and vintage == day:
                continue
            if mode == "failed" and vintage == day:
                actions["failed"].append(vintage)
                continue
            extra = report["supplements"][i]
            extra.update(vintage=vintage, completed=f"{vintage}T{hour}:28:00Z")
            history[f"actions/{vintage}/receipt.json"] = True
            actions["completed"][vintage] = extra["symbol"]
            if flagged:
                actions["review"][vintage] = extra["flags"] = [extra["symbol"] + "-div.json"]
            supplements.append(extra)
        if mode != "off":
            actions["next_symbol"] = quality.action_plan.ROTATION[len(supplements)]
            raw["actions"] = actions
            history["actions/start.txt"] = True
        status = quality.status(dict(history=history, daily=raw), at)
        assert status["ok"], status
        report.update(as_of=at.isoformat(), status=status, daily=daily, supplements=supplements,
                      first_scheduled_session=dates[0], first_delivery_verified=bool(n),
                      revisions_verified=n == 2, launch_comparison_verified=n == 2,
                      launch_sessions=verifier.launch_sessions(status, daily, supplements))
        report["commissioning"] = verifier.commissioning(report)
        states.add(report["commissioning"]["status"])
        delivery.delivery_checks(report)
    assert states == {"WAITING", "ATTENTION", "VERIFIED"}


if __name__ == "__main__":
    replay()
