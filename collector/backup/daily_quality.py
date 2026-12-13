"""Offline health of verified daily vintages, evaluated on every successful export."""
import sys
from datetime import UTC, date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE / "collect.py").is_file() else HERE.parent))
import actions as action_plan
import collect as c
import universe


def _dates(items):
    if not isinstance(items, list) or items != sorted(set(items)):
        raise ValueError("invalid daily dates")
    return set(items)


def evaluate(daily, completed, now):
    """Evaluate the daily summary against independently known complete receipt dates."""
    if now.tzinfo is None:
        raise ValueError("timezone required")
    local = now.astimezone(c.NY)
    today = local.date()
    start = daily["start"]
    activated = date.fromisoformat(start)
    if not (date(2026, 1, 1) <= activated <= today <= date(2028, 12, 31)
            and str(activated) == start):
        raise ValueError("outside supported calendar")
    calendar = c.CALENDAR.read_bytes()
    if c.sha(calendar) != c.CALENDAR_SHA256:
        raise ValueError("calendar mismatch")
    sessions = {day for day in calendar.decode("ascii").splitlines()
                if start <= day <= str(today)}
    # Evaluate the actual export time, even when Restic reused an older snapshot.
    # Allow the 18:15 ET oneshot its 18-minute timeout plus scheduling margin.
    due = sessions.copy()
    if (local.hour, local.minute) < (18, 35):
        due.discard(str(today))

    failed = _dates(daily["failed"])
    incomplete = _dates(daily["incomplete"])
    present = completed | failed | incomplete
    latest = max(completed, default=None)
    if (type(daily["verified"]) is not int or daily["verified"] != len(completed)
            or daily["latest"] != latest or not present <= sessions
            or len(present) != len(completed) + len(failed) + len(incomplete)
            or not _dates(daily["missed"]) <= sessions - present):
        raise ValueError("inconsistent daily replay")
    reviews = daily["review"]
    allowed = {f"{symbol}-{kind}.json" for symbol, kind in universe.PLAN}
    if not isinstance(reviews, dict) or not reviews.keys() <= completed:
        raise ValueError("invalid review date")
    for flags in reviews.values():
        if (not isinstance(flags, list) or not flags or len(flags) != len(set(flags))
                or not set(flags) <= allowed):
            raise ValueError("invalid daily review")

    # Replay cannot see dates before the first folder or after the last export.
    # Account for both, including a timer that never produced a first receipt.
    missing = due - present
    current = max(due | present, default=None)
    if current is None:
        state = "WAITING"
    elif current in failed:
        state = "FAILED"
    elif current in incomplete:
        state = "INCOMPLETE"
    elif current in missing:
        state = "MISSED"
    elif current in reviews:
        state = "REVIEW"
    else:
        state = "CLEAR"
    return dict(ok=True, status=state, start=start, expected=max(due, default=None),
                latest=latest, verified=len(completed), review=reviews,
                missed=sorted(missing), failed=sorted(failed), incomplete=sorted(incomplete))


def status(checkpoint, now=None):
    """Return only fixed error text. Analyzer failure never invalidates a backup."""
    try:
        completed = {name.removeprefix("daily-index/").removesuffix(".json")
                     for name in checkpoint["history"] if name.startswith("daily-index/")}
        at = now or datetime.now(UTC)
        result = evaluate(checkpoint["daily"], completed, at)
        if ("actions" in checkpoint["daily"]) != ("actions/start.txt" in checkpoint["history"]):
            raise ValueError("supplemental state missing")
        if "actions" in checkpoint["daily"]:
            actions = checkpoint["daily"]["actions"]
            active = {d for d in completed if d >= actions["start"]}
            local = at.astimezone(c.NY)
            if (not result["start"] <= actions["start"] <= str(local.date())
                    or str(date.fromisoformat(actions["start"])) != actions["start"]):
                raise ValueError("invalid activation date")
            done, failed = set(actions["completed"]), _dates(actions["failed"])
            receipts = {k.split("/")[1] for k in checkpoint["history"]
                        if k.startswith("actions/") and k.endswith("/receipt.json")}
            if receipts != done or not actions["review"].keys() <= done:
                raise ValueError("supplemental receipt inventory differs")
            rotation = action_plan.ROTATION
            for i, day in enumerate(sorted(done)):
                symbol = actions["completed"][day]
                if symbol != rotation[i % len(rotation)]:
                    raise ValueError("invalid rotation")
                if day in actions["review"]:
                    flags = actions["review"][day]
                    allowed = {f"{symbol}-{kind}.json" for kind in c.ENDPOINTS}
                    if (not flags or not isinstance(flags, list)
                            or flags != sorted(set(flags)) or not set(flags) <= allowed):
                        raise ValueError("invalid supplemental review")
            if actions["next_symbol"] != rotation[len(done) % len(rotation)]:
                raise ValueError("incorrect next symbol")
            if not (done | failed) <= active or done & failed:
                raise ValueError("invalid supplemental dates")
            due = {d for d in active if d < str(local.date()) or (local.hour, local.minute) >= (18, 50)}
            result["actions"] = dict(actions, missed=sorted(due - done - failed))
        return result
    except Exception:
        return dict(ok=False, error="daily quality check unavailable")
