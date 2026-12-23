"""Audit selected S&P 500 changes known at the last close before 2024 and later.

A change is evidence for that event only. These notices cannot supply the
population already held before the series began, or fill gaps in that series.
"""
import argparse
from datetime import date, timedelta
import json

from quantlab.calendar import xnys
from quantlab.stock_membership_events import membership_events

OPENING_CLOSE = "2023-12-29"


def _cutoff(day, calendar):
    history = membership_events(day)
    additions, removals, unlinked = [], [], []
    observed_additions = {}
    releases = set()
    quarterly = set()
    for event in history["events"]:
        published = date.fromisoformat(event["announced"])
        available = calendar.date_to_session(published + timedelta(days=1),
                                             direction="next").date().isoformat()
        if available > day:
            continue
        if not (calendar.is_session(event["effective"]) and event["effective"] <= day
                and event["source"].startswith("https://press.spglobal.com/" + event["announced"] + "-")
                and event["kind"] in ("quarterly", "off_cycle") and type(event["added"]) is bool):
            raise ValueError("Invalid dated index change")
        row = dict(event, available=available)
        releases.add(row["source"])
        if row["kind"] == "quarterly":
            quarterly.add(row["source"])
        if row["added"]:
            additions.append(row)
            observed_additions[row["symbol"]] = max(row["effective"], available)
        else:
            removals.append(row)
            # A previous ticker match does not establish stable security identity.
            if observed_additions.get(row["symbol"], "9999-12-31") >= row["effective"]:
                unlinked.append(row["symbol"])
            observed_additions.pop(row["symbol"], None)

    return dict(as_of=day, confirmed_additions=additions, confirmed_removals=removals,
                removals_without_observed_addition=unlinked,
                counts=dict(additions=len(additions), removals=len(removals),
                            notices=len(releases), quarterly_notices=len(quarterly),
                            off_cycle_notices=len(releases - quarterly),
                            removals_without_observed_addition=len(unlinked)),
                gaps=history["gaps"], roster=None, complete=False)


def report(as_of: str) -> dict:
    """Return the opening evidence and an independently dated audit as of an ISO day.

    For earlier requests the opening snapshot stops at the requested day.
    Re-query the original cutoff rather than backcasting later announcements.
    """
    calendar = xnys(date(2022, 12, 28), date(2025, 12, 31))
    current = _cutoff(as_of, calendar)
    opening = _cutoff(min(as_of, OPENING_CLOSE), calendar)
    return dict(schema=1, index="S&P 500", **current, opening=opening,
                missing_starting_population=True, missing_constituent_count=None,
                research_authorized=False, eligible_for_backtest=False,
                limitations=[
                    "No verified starting constituent list. The number of missing securities is unknown.",
                    "Selected changes establish individual events only. Off-cycle coverage is incomplete or unknown.",
                    "A ticker match does not prove continuous membership or security identity.",
                    "Index removal alone cannot establish delisting, shareholder proceeds or settlement.",
                ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("as_of")
    print(json.dumps(report(parser.parse_args().as_of), sort_keys=True))
