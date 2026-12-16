"""Read-only UTC operating-time account from saved group spans and worker stops."""
import argparse
import json
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta

from quantlab import historian as h, historian_daily as daily, historian_forecast as forecast
from quantlab import historian_resume as resume, historian_window as window


def account(day, clock, receipts, groups, checkpoint):
    start = datetime.combine(day, time.min, UTC)
    end = min(clock, start + timedelta(hours=20))
    h.require(daily.FIRST <= day < daily.EXPIRES and end >= start, "Expected an elapsed recurring window")
    linked = window.reservation_counts(receipts, groups, None)
    # Partition elapsed seconds once. Actual transfer takes precedence over the
    # no-start break, which takes precedence over a recorded wait.
    intervals = []
    def add(left, right, priority, label):
        h.require(left <= right, "Inverted time interval")
        if left < end and right > start and left < right:
            intervals.append((max(left, start), min(right, end), priority, label))

    for left, right in forecast._pauses(day, 20):
        add(left, right, 1, "scheduled_break")
    jobs = {r[1]: tuple(map(datetime.fromisoformat, r[2:4])) for r in receipts}
    for manifest, completed in groups:
        names = h._json(manifest)[:completed]
        spans = [jobs.pop(name) for name in names]
        add(spans[0][0], spans[-1][1], 0, "saved_transfer")
    for left, right in jobs.values():
        add(left, right, 0, "saved_transfer")

    stops = checkpoint.get("stops", [])
    if not stops and checkpoint.get("state") in daily.DONE:
        # Terminal state is known through close. Legacy failure causes are not.
        stops = [dict(started=checkpoint["updated"], reason_code="legacy_"+checkpoint["state"])]
    previous = start
    for stop in stops:
        left = datetime.fromisoformat(stop["started"])
        right = datetime.fromisoformat(stop["ended"]) if stop.get("ended") else max(left, end)
        h.require(previous <= left, "Overlapping worker stops")
        add(left, right, 2, "stop_"+stop["reason_code"])
        previous = right

    # Sweep boundaries, including zero-intake days and gaps before first wake.
    events = [(start, 0, 3, "unattributed"), (end, 0, 3, "unattributed")]
    for left, right, priority, label in intervals:
        events.extend(((left, 1, priority, label), (right, -1, priority, label)))
    active = Counter({(3, "unattributed"): 1})
    seconds = Counter()
    previous = start
    for moment, delta, priority, label in sorted(events):
        seconds[min(active)[1]] += (moment-previous).total_seconds()
        previous = moment
        active[priority, label] += delta
        if not active[priority, label]:
            del active[priority, label]
    elapsed = (end-start).total_seconds()
    transfer = seconds["saved_transfer"]
    return dict(utc_day=str(day), through=end.isoformat(), elapsed_seconds=elapsed,
                seconds={key: round(n, 3) for key,n in seconds.items() if n},
                local_requested_units=checkpoint.get("requested"),
                linked_units=linked["units_linked_to_archived_requests"], saved=len(receipts),
                saved_per_transfer_hour=round(len(receipts)*3600/transfer, 2) if transfer else None,
                saved_per_elapsed_hour=round(len(receipts)*3600/elapsed, 2) if elapsed else None)


def report(day):
    start = datetime.combine(day, time.min, UTC)
    end = start + timedelta(hours=20)
    checkpoint = window.read_json(resume.BASE / f"{day}.json", optional=True) or {}
    if checkpoint:
        h.require(checkpoint["vintage"] == str(daily.VINTAGE)
                  and datetime.fromisoformat(checkpoint["starts"]) == start
                  and datetime.fromisoformat(checkpoint["ends"]) == end, "Wrong worker checkpoint")
    with forecast.archive_snapshot(h.ROOT / f"{daily.VINTAGE}.sqlite") as db:
        receipts, _, groups, outside = window.receipts_and_history(db, start, end)
    h.require(not outside, "Reservation after close")
    return account(day, h.now(), receipts, groups, checkpoint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", type=date.fromisoformat)
    print(json.dumps(report(parser.parse_args().day), indent=2))
