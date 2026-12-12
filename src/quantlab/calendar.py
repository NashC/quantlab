"""XNYS regular closes and modeled Sunday decision cutoffs."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars
from exchange_calendars.exchange_calendar import ExchangeCalendar

from quantlab.contracts import DecisionSession

NEW_YORK = ZoneInfo("America/New_York")


def xnys(first: date, last: date) -> ExchangeCalendar:
    # Both sides leave room for complete boundary weeks.
    return exchange_calendars.get_calendar(
        "XNYS", start=first - timedelta(days=7), end=last + timedelta(days=7),
    )


def weekly_schedule(
    calendar: ExchangeCalendar, first_signal: date, last_mark: date,
) -> tuple[DecisionSession, ...]:
    decisions = []
    for session in calendar.sessions_in_range(first_signal, last_mark):
        signal = session.date()
        next_session = calendar.next_session(session).date()
        sunday = signal + timedelta(days=6 - signal.weekday())
        if next_session <= sunday:
            continue
        if next_session > last_mark:
            break
        cutoff = datetime.combine(sunday, time(18), NEW_YORK).astimezone(UTC)
        decisions.append(DecisionSession(signal, cutoff, next_session))
    if not decisions or decisions[0].signal_session != first_signal:
        raise ValueError("The first signal must be the final regular session of its week, with a fill in range")
    return tuple(decisions)
