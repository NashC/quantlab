"""P82.3 · Point-in-time US common stock membership and lagged liquidity."""

from datetime import date, timedelta
from decimal import Context, Decimal, InvalidOperation, localcontext
from functools import lru_cache

from quantlab import stock_master
from quantlab.calendar import xnys
from quantlab.historian import require


def _day(raw):
    require(type(raw) is str and date.fromisoformat(raw).isoformat() == raw, "Expected ISO day")
    return raw


@lru_cache(maxsize=256)
def _window(decision, lookback):
    last = date.fromisoformat(decision)
    start = last - timedelta(days=lookback * 2 + 30)
    dates = xnys(start, last).sessions_in_range(start, last)
    require(len(dates) >= lookback and dates[-1].date() == last, "Expected XNYS decision session")
    return tuple(d.date().isoformat() for d in dates[-lookback:])


def _positive(raw):
    # Bound precision and magnitude to sum all supported products exactly.
    require(type(raw) in (str, int, float, Decimal), "Expected numeric observation")
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        raise ValueError("Invalid numeric observation") from None
    require(value.is_finite() and value > 0 and value.adjusted() <= 21
            and value.as_tuple().exponent >= -16, "Invalid price or volume")
    return value


def _visible(records, decision):
    for row in records:
        require(type(row) is dict, "Expected dated evidence")
        known = _day(row.get("known"))
        if known <= decision:
            yield known, row


def _members(records, decision, active):
    changes = {}
    for known, row in _visible(records, decision):
        effective = _day(row.get("effective"))
        if effective > decision:
            continue
        code, state = row.get("security_id"), row.get("member")
        require(type(code) is str and code.strip() == code and code and type(state) is bool,
                "Invalid membership event")
        key = (effective, known)
        events = changes.setdefault(code, {})
        require(key not in events, "Duplicate membership event")
        events[key] = state
    require(active <= changes.keys(), "Unknown membership for active security")
    members = {code for code, events in changes.items() if events[max(events)]}
    require(members <= active, "Missing active listing for member")
    return members


def select(master, membership, bars, decision, *, lookback=63, min_dollar_volume=0):
    """Screen at the decision close for trading strictly later.

    Supply a complete scoped security master and membership change log. Events
    use security_id, member (bool), effective and known. Raw USD bars use ticker,
    session, close, volume and known. All dates are ISO strings. The known day
    is the first close at which the record was available. Later publications
    can correct the same effective day or session. Do not pass a current-only
    directory or overwrite previous vintages before calling this routine.

    Missing identity or membership evidence blocks the decision. A member
    without a full liquidity window is excluded, never backfilled.
    """
    require(type(lookback) is int and 1 <= lookback <= 252, "Invalid lookback")
    require(type(min_dollar_volume) is int and 0 <= min_dollar_volume <= 10**12,
            "Invalid dollar volume threshold")
    days = _window(_day(decision), lookback)
    require(isinstance(membership,(list,tuple)) and isinstance(bars,(list,tuple)),
            "Require replayable membership and bar records")
    mappings = stock_master.indexes(master,days,decision)
    active = set(mappings[decision].values())
    require(active, "No active securities at decision")
    members = _members(membership, decision, active)
    observations = {code: {} for code in members}
    with localcontext(Context(prec=96)):
        for known, row in _visible(bars, decision):
            day = _day(row.get("session"))
            require(day <= known, "Bar published before session")
            if day < days[0]:
                continue
            require(day in mappings, "Unexpected non-session bar")
            ticker = row.get("ticker")
            require(type(ticker) is str and ticker in mappings[day], "Unknown ticker on bar date")
            code = mappings[day][ticker]
            if code not in members:
                continue
            versions = observations[code].setdefault(day, {})
            require(known not in versions, "Ambiguous daily observation")
            versions[known] = _positive(row.get("close")) * _positive(row.get("volume"))

        eligible, exclusions, means = [], {}, {}
        for code in sorted(active):
            if code not in members:
                exclusions[code] = "not_member"
                continue
            history = observations[code]
            if len(history) != lookback:
                exclusions[code] = "incomplete_liquidity_window"
                continue
            total = sum(v[max(v)] for v in history.values())
            means[code] = str(total / lookback)
            if total < min_dollar_volume * lookback:
                exclusions[code] = "below_liquidity_threshold"
            else:
                eligible.append(code)
    return dict(eligible=eligible, exclusions=exclusions, mean_dollar_volume=means,
                decision=decision, sessions=list(days), research_authorized=False)
