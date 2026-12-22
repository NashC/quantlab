"""P82 same-session US stock actions on stable security IDs and unadjusted shares.

The caller supplies a complete action slice and authenticates source references.
All cash terms are USD per opening share, including on split days. Fractional
shares are retained. Deferred payments, uncertain exits and ambiguous chains
stop the simulation. No assumption of zero recovery follows from a missing bar.
"""
from datetime import date
from decimal import Context, Decimal, InvalidOperation, localcontext

from quantlab.historian import require


_BASE = {"security_id", "kind", "session", "known_on", "evidence"}
_CASH = {"cash_per_share", "settlement"}
_FIELDS = {
    "split": {"ratio"},
    "dividend": _CASH,
    "merger": _CASH | {"successor_id", "ratio"},
    "delisting": _CASH,
    "bankruptcy": _CASH,
}
_ZERO = Decimal(0)


def _day(value):
    require(type(value) is str and date.fromisoformat(value).isoformat() == value,
            "Expected an ISO session date")
    return value


def _label(value):
    require(type(value) is str and value and value == value.strip() and value.isprintable(),
            "Missing or invalid security ID or action evidence")
    return value


def _number(value):
    require(type(value) in (str, int, Decimal), "Expected explicit decimal action terms")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid action amount") from exc
    require(amount.is_finite() and amount >= 0 and
            (not amount or -1000 <= amount.adjusted() <= 1000), "Invalid action amount")
    return amount


def _validate(events, session):
    changes, dividends, successors, exited = set(), set(), set(), set()
    for event in events:
        require(type(event) is dict and type(event.get("kind")) is str
                and event["kind"] in _FIELDS and event.keys() == _BASE | _FIELDS[event["kind"]],
                "Unknown action or missing action terms")
        kind, sid = event["kind"], _label(event["security_id"])
        _label(event["evidence"])
        require(_day(event["session"]) == session and _day(event["known_on"]) <= session,
                "Action outside session or unavailable at close")
        seen = dividends if kind == "dividend" else changes
        require(sid not in seen, "Duplicate or conflicting actions")
        seen.add(sid)
        if kind != "split":
            require(_day(event["settlement"]) == session, "Cannot spend unsettled proceeds")
            amount = _number(event["cash_per_share"])
            if kind == "dividend":
                require(amount > 0, "Dividend must be positive")
        if kind == "split":
            require(_number(event["ratio"]) > 0, "Split ratio must be positive")
        if kind == "merger":
            ratio = _number(event["ratio"])
            if event["successor_id"] is None:
                require(not ratio and amount > 0, "Invalid cash-only merger")
            else:
                successors.add(_label(event["successor_id"]))
                require(ratio > 0, "Missing successor shares")
        if kind not in ("split", "dividend"):
            exited.add(sid)
    require(not successors.intersection(changes), "Ambiguous simultaneous successor action")
    return sorted(exited)


def apply_actions(positions, cash, events, session):
    """Apply one session atomically, before any new trades at that close.

    Provide session, known_on, security_id, evidence and kind on each event.
    A split supplies ratio (new shares per old). Other events require
    settlement and cash_per_share, even for a documented total loss. A merger
    also supplies ratio and successor_id (zero and None for an all-cash deal).
    Exited IDs include unheld securities so they cannot be purchased that day.
    """
    _day(session)
    require(type(positions) is dict and type(events) is list, "Expected positions and action list")
    with localcontext(Context(prec=80)):
        opening = {_label(sid): _number(qty) for sid, qty in positions.items()}
        require(all(opening.values()), "Hold only positive stock quantities")
        balance = _number(cash)
        exited = _validate(events, session)
        holdings = opening.copy()
        ledger = []
        for event in sorted(events, key=lambda e: (e["security_id"], e["kind"])):
            sid, kind = event["security_id"], event["kind"]
            if sid not in opening:
                continue
            shares = opening[sid]
            proceeds = shares * _number(event.get("cash_per_share", 0))
            balance += proceeds
            issued = shares * _number(event.get("ratio", 0))
            if kind == "split":
                holdings[sid] = issued
            elif kind != "dividend":
                del holdings[sid]
                if issued:
                    target = event["successor_id"]
                    holdings[target] = holdings.get(target, _ZERO) + issued
            ledger.append(dict(event=event.copy(), opening_shares=shares,
                               cash_received=proceeds, shares_issued=issued))
        return dict(positions=holdings, cash=balance, exited=exited, ledger=ledger)
