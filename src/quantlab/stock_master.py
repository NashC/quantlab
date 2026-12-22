"""Resolve dated US primary listings from explicit, append-only identity evidence.

Every mapping is a dict with exactly the following fields.

* security_id identifies a security or share class across renames. Never use
  an issuer ID spanning classes. listing_id identifies one listing of that
  security and cannot be transferred to a new security.
* ticker is the uppercase US symbol. Only one primary mapping per security
  may be active on a session. A merger into another security requires an
  explicit settlement outside this module.
* start is inclusive and end exclusive (None for open). To record a newly
  documented closure, append the same mapping and start with a later
  known_on and the exclusive end. Keep the original open assertion.
* known_on is the first session close when the evidence was available,
  inclusive. All dates are ISO calendar dates. After-close evidence must
  be assigned to the next decision session.
* source identifies the backing record, e.g. an immutable receipt digest.

Callers must verify sources and supply the trading calendar. A current
directory alone does not establish a historical mapping. These functions
neither infer identity from names nor grant research eligibility.
"""
from bisect import bisect_right
from datetime import date
import re

from quantlab.historian import ENCODED_SYMBOL, require


_FIELDS = {"security_id", "listing_id", "ticker", "start", "end", "known_on", "source"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


def _date(value):
    require(type(value) is str and len(value) == 10 and
            date.fromisoformat(value).isoformat() == value, "Expected an ISO session date")
    return value


def _ticker(value):
    require(type(value) is str and ENCODED_SYMBOL.fullmatch(value) and value == value.upper(),
            "Expected a canonical US ticker")


def indexes(records, sessions, as_of):
    """Validate visible evidence once and share unchanged maps across the lookback."""
    _date(as_of)
    require(isinstance(sessions,(tuple,list)) and sessions and all(_date(day) <= as_of for day in sessions),
            "Cannot resolve a future session")
    require(isinstance(records, (list, tuple)), "Expected dated listing records")
    owners = {}
    intervals = {}
    for row in records:
        require(isinstance(row, dict), "Expected a listing record")
        if _date(row.get("known_on")) > as_of:
            continue
        require(row.keys() == _FIELDS, "Expected dated listing fields")
        require(type(row["source"]) is str and row["source"].strip() and
                row["source"].isprintable(), "Missing listing evidence")
        sid, lid = row["security_id"], row["listing_id"]
        require(all(type(v) is str and _ID.fullmatch(v) for v in (sid, lid)),
                "Invalid security or listing ID")
        require(owners.setdefault(lid, sid) == sid, "Listing belongs to multiple securities")
        _ticker(row["ticker"])
        start, end = _date(row["start"]), row["end"]
        require(end is None or start < _date(end), "Invalid listing interval")
        key = sid, lid, row["ticker"], start
        evidence = intervals.setdefault(key, {})
        # Identical assertions from multiple sources can corroborate each other.
        # A later confirmation cannot hide contradictory earlier evidence.
        select = max if end is None else min
        evidence[end] = select(evidence.get(end, row["known_on"]), row["known_on"])

    boundaries = set()
    spans = []
    for (sid, lid, ticker, start), evidence in intervals.items():
        opened = evidence.pop(None, None)
        require(len(evidence) <= 1, "Conflicting listing end dates")
        if evidence:
            end, closed = next(iter(evidence.items()))
            require(opened is None or opened < closed, "Conflicting open and closed listings")
            boundaries.add(end)
        else:
            end = None
        boundaries.add(start)
        spans.append((sid,ticker,start,end))
    changes = sorted(boundaries)
    maps, result = {}, {}
    for session in sessions:
        block = bisect_right(changes,session)
        if block not in maps:
            active, securities = {}, set()
            for sid,ticker,start,end in spans:
                if session < start or (end and session >= end):
                    continue
                require(ticker not in active, "Ambiguous ticker assignment")
                require(sid not in securities, "Ambiguous primary security listing")
                active[ticker] = sid
                securities.add(sid)
            maps[block] = active
        result[session] = maps[block]
    return result


def index(records, session, as_of):
    return indexes(records,[session],as_of)[session]


def resolve(records, ticker, session, as_of):
    """Return one stable security ID or reject a missing or disputed mapping."""
    _ticker(ticker)
    active = index(records, session, as_of)
    require(ticker in active, "Unknown ticker on the requested session")
    return active[ticker]
