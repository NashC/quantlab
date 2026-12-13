"""Compare the Treasury study's IEF closes with a pinned public history through April 2020."""

import argparse
import csv
import io
import os
import sys
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path

from quantlab.bar_diagnostics import _HALF_CENT, _bp
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, verify
from quantlab.history_compare import _load, _window
from quantlab.history_coverage import STARTS
from quantlab.history_inventory import _build, _replay
from quantlab.history_qualification import _price_flags
from quantlab.history_sources import _group, _label, _read
from quantlab.price_evidence import _OTHER, _price

_PUBLIC = "fb1935f038495d9c05224882b52cc66b419d7b1ff78f91e01651c84a6cb866e0"
_SOURCE = "https://www.kaggle.com/datasets/jacksoncrow/stock-market-dataset"
_PRIOR, _EX = "2007-08-31", "2007-09-04"
_CASH = "0.333602"  # iShares and ETFIQ/Tiingo, see P12_PRICES.md
_START, _END = date(2007, 5, 30), date(2026, 12, 11)


def _public(data):
    # The archive rows have no ticker. Pin the exact IEF member before parsing.
    if digest(data) != _PUBLIC:
        raise ValueError("Expected the pinned etfs/IEF.csv member")
    return {r["Date"]: dict(close=r["Close"], adjusted_close=r["Adj Close"])
            for r in csv.DictReader(io.StringIO(data.decode("utf-8")))}


def _event(bars):
    prior, current = bars[_PRIOR], bars[_EX]
    start, end = _price(prior["close"]), _price(current["close"])
    raw = end / start
    economic = (end + Fraction(_CASH)) / start
    # Compare the two conventions on each feed's own closes. Rounding is display-only.
    if start <= Fraction(_CASH):
        raise ValueError("Nonpositive prior price after discounting cash")
    discounted = end / (start - Fraction(_CASH))
    result = dict(backward_adjustment_bp=_bp(discounted - 1, 2), adjusted_minus_backward_bp=None,
                  price_bp=_bp(raw - 1, 2), with_cash_bp=_bp(economic - 1, 2),
                  adjusted_bp=None, adjusted_minus_price_bp=None, adjusted_minus_with_cash_bp=None)
    if "adjusted_close" in prior and "adjusted_close" in current:
        growth = _price(current["adjusted_close"]) / _price(prior["adjusted_close"])
        result.update(adjusted_minus_backward_bp=_bp(growth - discounted, 2),
                      adjusted_bp=_bp(growth - 1, 2), adjusted_minus_price_bp=_bp(growth - raw, 2),
                      adjusted_minus_with_cash_bp=_bp(growth - economic, 2))
    return result


def _matches(quote, a, b):
    return [name for name, close in (("eodhd", a), ("marilux", b)) if abs(close - quote) <= _HALF_CENT]


def _compare(days, eodhd, marilux, public):
    # Include agreement dates as controls. Check every unrounded observation first.
    paths = {"eodhd": eodhd, "marilux": marilux}
    last = max(public)
    disputes, controls = [], []
    for day in days:
        if day not in eodhd or day not in marilux:
            raise ValueError(f"Missing study close on {day}")
        a, b = (_price(path[day]["close"]) for path in paths.values())
        disputed = abs(a - b) > _HALF_CENT
        item = dict(date=day, public_close=None, matches=None, cent_matches=None)
        if day in public:
            text = public[day]["close"]
            value = _price(text)
            item.update(public_close=text, matches=_matches(value, a, b),
                        cent_matches=_matches(Fraction(round(value * 100), 100), a, b))
        elif day <= last:
            raise ValueError(f"Missing public history within overlap on {day}")
        if disputed:
            disputes.append(item)
        elif item["matches"] is not None and len(item["matches"]) < 2:
            controls.append(item)
    covered = [r for r in disputes if r["matches"] is not None]
    overlap = sum(day in public for day in days)
    return dict(study_sessions=len(days), public_sessions=overlap, public_through=last,
                disputed=disputes, disputed_covered=len(covered),
                matches={s: sum(s in row["matches"] for row in covered) for s in paths},
                controls=overlap - len(covered), control_exceptions=controls,
                ex_date=_EX, prior=_PRIOR, cash_scenario=_CASH,
                returns={s: _event(rows) for s, rows in dict(paths, public=public).items()})


def _staged(files, manifest, staged):
    """Accept a raw-only inventory. Never combine different ZIP groups or sessions."""
    fund = manifest["funds"]["IEF"]
    if not fund["raw"] or fund["raw"]["invalid_bars"] or fund["raw"]["unexpected_rows"]:
        raise ValueError("Expected valid staged IEF bars")
    raw = {day: r for (symbol, day), r in staged["raw"].items() if symbol == "IEF"}
    if not fund["adj"]:
        return raw
    groups = {}
    for name, data in files.items():
        if not name.endswith(".zip"):
            continue
        mode = "raw" if "_day_raw_" in name else "adj"
        members = _group(name, data, mode)
        if any(symbol == "IEF" for symbol, day in members):
            groups[mode] = (_label(name, mode)[2:], members.keys())
    if not groups.get("raw") or groups["raw"] != groups.get("adj"):
        raise ValueError("Match IEF ZIP tickers, session keys and requested dates")
    (start, through), _ = groups["raw"]
    first = max(STARTS["IEF"], start)
    calendar = xnys(first, through)
    expected = [s.date().isoformat() for s in calendar.sessions_in_range(first, through)]
    if sorted(raw) != expected:
        raise ValueError("Missing or unexpected IEF sessions in staged pair")
    if all(_price(raw[d]["close"]) == _price(staged["adj"]["IEF", d]["close"]) for d in expected):
        raise ValueError("Identical raw and adjusted histories cannot substantiate the IEF distribution check")
    bars = [dict(date=day, **raw[day]) for day in expected]
    flags = _price_flags("IEF", bars, staged["adj"], through.isoformat())
    if flags:
        raise ValueError(f"Invalid staged IEF adjustment on {flags[0]['date']}")
    return {day: dict(row, adjusted_close=staged["adj"]["IEF", day]["close"]) for day, row in raw.items()}


def _imported(home, key):
    # A snapshot preserves the normalized adjusted close but not the adjusted OHLC.
    # Reopen the actual pair to apply the same tests as an unapproved delivery.
    manifest = verify(home, key, current=True)
    groups = [g for g in manifest["sources"] if "IEF" in g["symbols"]]
    if manifest["provider"] != "Marilux" or len(groups) != 1:
        raise ValueError("Expected a Marilux IEF price pair")
    files = {name: _blob(home / "history" / "objects", sha)
             for name, sha in groups[0]["files"].items() if name.endswith(".zip")}
    if len(files) != 2:
        raise ValueError("Expected original raw and adjusted IEF ZIPs")
    receipt, _, prices = _build(files, date.fromisoformat(manifest["through"]),
                                datetime.fromisoformat(manifest["observed_at_utc"]))
    return receipt, _staged(files, receipt, prices)


def investigate(home, data, eodhd_snapshot, *, inventory=None, marilux_snapshot=None):
    public = _public(data)
    if bool(inventory) == bool(marilux_snapshot):
        raise ValueError("Supply one staged or paired Marilux reference")
    left, panels, _ = _load(home, eodhd_snapshot, include_splits=True)
    if left["provider"] != "EODHD" or "IEF" not in panels:
        raise ValueError("Expected EODHD IEF")
    cover = left["prices"]["IEF"]["split_coverage"]
    panel = panels["IEF"]
    if (not cover or cover["first"] > _START.isoformat() or cover["through"] < max(public)
            or panel["actions"] == "missing" or panel["splits"]):
        raise ValueError("Cannot compare split-adjusted prices without a covering no-split scenario")
    if inventory:
        files, right, _, staged = _replay(home, inventory, None)
        reference = _staged(files, right, staged)
    else:
        right, reference = _imported(home, marilux_snapshot)
    if right["provider"] != "Marilux":
        raise ValueError("Expected Marilux IEF")
    _, days = _window(["IEF"], _START, _END, min(left["through"], right["through"]))
    candidate = {r["date"]: r for r in panel["bars"]}
    return dict(schema=2, purpose="ief_secondary_comparison", status="REVIEW", research_authorized=False,
                independence="unverified", start=days[0], through=days[-1],
                inputs=dict(eodhd_snapshot=eodhd_snapshot, inventory=inventory, marilux_snapshot=marilux_snapshot,
                            public_sha256=_PUBLIC, source=_SOURCE, member="etfs/IEF.csv"),
                **_compare(days, candidate, reference, public))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--eodhd-snapshot", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--inventory")
    group.add_argument("--marilux-snapshot")
    parser.add_argument("--public", type=Path, help="Original etfs/IEF.csv, defaults to stdin")
    parser.add_argument("--quotes", action="store_true", help="Emit secondary observations for price_episodes")
    args = vars(parser.parse_args())
    source, quotes = args.pop("public"), args.pop("quotes")
    data = _read(source) if source else sys.stdin.buffer.read(1024 * 1024)
    report = investigate(data=data, **args)
    if quotes:
        print(_OTHER)
        for row in report["disputed"]:
            if row["public_close"] is not None:
                print(f"IEF,{row['date']},{row['public_close']},secondary,{_SOURCE},{_PUBLIC}")
    else:
        sys.stdout.buffer.write(json_bytes(report))


if __name__ == "__main__":
    main()
