"""Session-date screening for the fixed first worldwide venue sample."""

from datetime import date, timedelta

import exchange_calendars

from quantlab.historian_daily import FIRST, VENUE_SAMPLE


VENUE_CALENDARS = {"LSE": "XLON", "TO": "XTSE", "XETRA": "XETR"}
IDENTITIES = {(market, code): isin for market, code, isin in VENUE_SAMPLE}
QUOTE_UNITS = {
    ("LSE", "VUSA"): "GBP", ("LSE", "VWRL"): "GBP", ("LSE", "SHEL"): "GBX",
    ("TO", "XIU"): "CAD", ("TO", "XIC"): "CAD", ("TO", "RY"): "CAD",
    ("XETRA", "EUNL"): "EUR", ("XETRA", "EXS1"): "EUR", ("XETRA", "SAP"): "EUR",
}
AUDIT_START = FIRST.replace(year=FIRST.year - 1)
AUDIT_END = FIRST - timedelta(days=1)


def cohort_diagnostic(market, code, *, venue, isin, quote_units, sessions):
    """Check the observed overlap with one year of scheduled sessions.

    A matched directory entry identifies the sampled listing. It provides no
    effective first or last trading date. Dates outside the observed overlap
    and the pilot audit year are outside the result.
    """
    address = (market, code)
    expected_isin = IDENTITIES.get(address)
    if expected_isin is None:
        return None
    calendar_name = VENUE_CALENDARS[market]
    result = dict(calendar=calendar_name, calendar_library_version=exchange_calendars.__version__,
                  audit_start=str(AUDIT_START), audit_end=str(AUDIT_END),
                  expected_directory_isin=expected_isin, expected_quote_units=QUOTE_UNITS[address])
    if (venue, isin, quote_units) != (market, expected_isin, QUOTE_UNITS[address]):
        return dict(result, state="directory_mismatch")
    observed = {date.fromisoformat(day) if isinstance(day, str) else day for day in sessions}
    observed = {day for day in observed if AUDIT_START <= day <= AUDIT_END}
    if not observed:
        return dict(result, state="no_observations_in_audit_window")
    start, end = min(observed), max(observed)
    calendar = exchange_calendars.get_calendar(calendar_name, start=AUDIT_START, end=AUDIT_END)
    expected = {session.date() for session in calendar.sessions if start <= session.date() <= end}
    return dict(result, state="screened" if len(observed) >= 2 and expected else "insufficient_coverage",
                observed_start=str(start), observed_end=str(end), observed_sessions=len(observed),
                expected_sessions=len(expected), missing_sessions=len(expected - observed) if expected else None,
                off_calendar_sessions=len(observed - expected))
