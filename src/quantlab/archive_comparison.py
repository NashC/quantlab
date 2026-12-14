"""Compare verified ETF vintages using only the standard library in both environments."""

from datetime import datetime
from decimal import Decimal


def vintage(key, symbol, files, panel, read_object):
    receipt = read_object(files["receipt.json"])
    bars = {r["date"]: (Decimal(r["close"]), Decimal(r["adjusted_close"])) for r in panel["bars"]}
    if not bars or len(bars) != len(panel["bars"]):
        raise ValueError("Expected distinct closing sessions")

    def events(kind):
        name = f"{symbol}-{kind}.json"
        meta = receipt["files"][name]
        if kind == "div":
            rows = read_object(files[name])
            values = {r["date"]: (r["currency"], Decimal(r["unadjustedValue"]), Decimal(r["value"]),
                                  r.get("declarationDate"), r.get("recordDate"), r.get("paymentDate"))
                      for r in rows}
        else:
            rows = panel["splits"]
            values = {r["date"]: Decimal(r["ratio"]) for r in rows}
        if len(rows) != len(values):
            raise ValueError("Duplicate action dates")
        return meta["first"], meta["through"], values

    return dict(snapshot=key, completed=datetime.fromisoformat(receipt["completed"]),
                bars=bars, dividends=events("div"), splits=events("splits"))


def preferred(captures):
    # Match the warehouse ordering, using original dates and UTC completion times.
    ordered = sorted(captures, key=lambda v: v["snapshot"])
    ordered.sort(key=lambda v: v["completed"], reverse=True)
    ordered.sort(key=lambda v: min(v["bars"]))
    return max(ordered, key=lambda v: max(v["bars"]))["snapshot"]


def _changes(left, right):
    first, last = max(left[0], right[0]), min(left[1], right[1])
    a, b = left[2], right[2]
    dates = sorted(d for d in a.keys() | b.keys() if first <= d <= last and a.get(d) != b.get(d))
    return dict(window=[first, last] if first <= last else None, changed_dates=dates,
                shared=sum(first <= d <= last for d in a.keys() & b.keys()))


def compare(selected, other):
    a, b = selected["bars"], other["bars"]
    common = a.keys() & b.keys()
    raw = [d for d in common if a[d][0] != b[d][0]]
    adjusted = [d for d in common if a[d][1] != b[d][1]]
    return dict(other=other["snapshot"], overlap=len(common), raw_changes=len(raw),
                adjusted_changes=len(adjusted), first_difference=min(raw + adjusted, default=None),
                dividends=_changes(selected["dividends"], other["dividends"]),
                splits=_changes(selected["splits"], other["splits"]))


def action_revisions(comparison):
    return any(comparison[k]["changed_dates"] for k in ("dividends", "splits"))
