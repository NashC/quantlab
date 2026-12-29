"""Undo EODHD share-unit restatements. No adjusted prices or future returns."""
from bisect import bisect_right
from datetime import date
from decimal import Decimal
from fractions import Fraction
import csv
import json
from pathlib import Path


def day(s):
    s = str(s)
    if date.fromisoformat(s).isoformat() != s:
        raise ValueError("Noncanonical date")
    return s


class Basis:
    def __init__(self, fetched, splits, tail=1):
        self.fetched = day(fetched)
        self.truncated = Fraction(tail) != 1
        by_date = {}
        for when, terms in splits:
            when = day(when)
            if when > self.fetched:
                continue
            a, b = (Fraction(x) for x in terms.split("/"))
            if when in by_date or a <= 0 or b <= 0:
                raise ValueError("Ambiguous split schedule")
            by_date[when] = a / b
        self.dates = sorted(by_date)
        self.factors = [Fraction(tail)]
        if self.factors[0] <= 0:
            raise ValueError("Invalid residual split factor")
        for when in reversed(self.dates):
            self.factors.append(self.factors[-1] * by_date[when])
        self.factors.reverse()

    def factor(self, session):
        if day(session) > self.fetched or (
            self.truncated and str(session) > "2020-12-31"
        ):
            raise ValueError("Outside discovery or receipt")
        return self.factors[bisect_right(self.dates, str(session))]

    def shares(self, session, volume):
        v = Fraction(str(volume)) / self.factor(session)
        if v < 0:
            raise ValueError("Negative volume")
        return Decimal(v.numerator) / Decimal(v.denominator)


def history_basis(history):
    if history.get("volume_basis") == "as_traded" and "receipts" not in history:
        # Explicit as-traded fixtures require no provider conversion.
        return Basis("9999-12-31", [])
    if not history.get("receipts"):
        raise ValueError("Missing volume provenance")
    receipts = {r["kind"]: r for r in history["receipts"]}
    if len(receipts) != len(history["receipts"]):
        raise ValueError("Ambiguous receipts")
    eod, actions = receipts["eod"], receipts["splits"]
    fetched = eod["received"][:10]
    if (
        actions["received"][:10] < fetched
        or len(history["splits"]) != actions["source_rows"]
    ):
        raise ValueError("Incomplete split coverage")
    if any(x["receipt"] != actions["receipt"] for x in history["splits"]):
        raise ValueError("Mismatched split receipt")
    return Basis(fetched, [(x["ex_date"], x["terms"]) for x in history["splits"]])


def _unique_events(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated split date")
    return result


def schedules(path, market=None):
    result = {}
    with Path(path).open(newline="") as stream:
        for row in csv.DictReader(stream):
            if market and row["market"] != market:
                continue
            key = int(row["id"])
            if key in result:
                raise ValueError("Duplicate price receipt")
            if row["issue"]:
                result[key] = None
                continue
            events = json.loads(row["events"], object_pairs_hook=_unique_events)
            if not isinstance(events, dict):
                raise ValueError("Expected dated split terms")
            if any(d > "2020-12-31" or d > row["fetched"] for d in events):
                raise ValueError("Invalid discovery split date")
            terms = [(d, v if "/" in v else v + "/1") for d, v in events.items()]
            result[key] = Basis(row["fetched"], terms, row["factor_after_cutoff"])
    return result


def frozen():
    """Bind the sidecar explicitly. Never infer no splits from a missing file."""
    import os
    from hashlib import sha256

    path = os.getenv("QL_SPLIT_BASIS")
    if not path or sha256(Path(path).read_bytes()).hexdigest() != os.getenv(
        "QL_SPLIT_SHA256"
    ):
        raise ValueError("Supply the matching verified split basis and SHA256")
    return schedules(path)


def traded(frame, days, basis=None):
    from quantlab.gold_rebuild import normalize

    calendar = [str(d)[:10] for d in days]
    return normalize(frame, calendar, frozen() if basis is None else basis)


def register(db):
    """Expose nonoverlapping session intervals for panels keyed by price receipt ID."""
    import pandas as pd

    rows = []
    for key, schedule in frozen().items():
        if schedule is None:
            continue
        if schedule.fetched < "2020-12-31":
            raise ValueError("Stale split coverage")
        ends = [*schedule.dates, "2021-01-01"]
        for first, stop, factor in zip(
            ["1900-01-01", *schedule.dates], ends, schedule.factors, strict=True
        ):
            rows.append((key, first, stop, float(factor)))
    db.register(
        "split_intervals",
        pd.DataFrame(rows, columns=["id", "since", "until_day", "divisor"]),
    )
