"""Offline, per-fund sensitivity to the two price series in a P9 audit."""

import argparse
import json
import os
from datetime import date
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.historical_audit import price_summary
from quantlab.history import _blob
from quantlab.history_compare import _window, diagnose_snapshot
from quantlab.history_coverage import STARTS
from quantlab.history_inventory import _replay
from quantlab.history_sources import _json, _read
from quantlab.history_workbooks import gld_prices
from quantlab.return_reconstruction import _bp


def _path(days, rows, field, splits):
    shares = Fraction(1)
    levels = []
    peak = loss = 0
    peak_day = trough = onset = None
    for day, row in zip(days, rows, strict=True):
        if day != row["date"] or Fraction(row[field]) <= 0:
            raise ValueError("Expected strictly aligned positive prices")
        if levels:
            shares *= splits.get(day, 1)
        value = shares * Fraction(row[field])
        levels.append(value)
        if value >= peak:
            peak, peak_day = value, day
        if 1 - value / peak > loss:
            loss, onset, trough = 1 - value / peak, peak_day, day
    returns = [b / a - 1 for a, b in pairwise(levels)]
    return levels[-1] / levels[0] - 1, loss, (onset, trough), returns


def _volatility(returns):
    values = [Decimal(r.numerator) / Decimal(r.denominator) for r in returns]
    if min(values) == max(values):
        return Decimal(0)
    mean = sum(values) / len(values)
    return (252 * sum((r - mean) ** 2 for r in values) / (len(values) - 1)).sqrt()


def _metrics(days, left, right, splits=None):
    """None selects independently adjusted series. An empty ledger selects price only."""
    field = "adjusted_close" if splits is None else "close"
    a, b = (_path(days, rows, field, splits or {}) for rows in (left, right))
    x, y = a[3], b[3]
    gaps = [u - v for u, v in zip(x, y, strict=True)]
    worst = max(range(len(gaps)), key=lambda i: abs(gaps[i]))
    volatility = None
    if len(gaps) >= 2:
        with localcontext(Context(prec=64)):
            volatility = _bp(Fraction(_volatility(x) - _volatility(y)))
    return dict(return_gap_bp=_bp(a[0] - b[0]), drawdown_gap_bp=_bp(a[1] - b[1]),
                drawdown_dates=dict(candidate=a[2], reference=b[2]),
                volatility_gap_bp=volatility, worst_daily_gap_bp=_bp(gaps[worst]),
                worst_daily_date=days[worst + 1] if gaps[worst] else None,
                daily_gaps_over_one_bp=sum(abs(gap) * 10000 > 1 for gap in gaps))


def _compare(days, panel, reference, paired, diagnostic):
    closes = diagnostic["closes"]
    price = adjusted = None
    if (closes and closes["compared"] == len(days)
            and not any(row["unexpected"] for row in diagnostic["coverage"].values())):
        bars = [r for r in panel["bars"] if days[0] <= r["date"] <= days[-1]]
        other = [r for r in reference if days[0] <= r["date"] <= days[-1]]
        splits = {r["date"]: Fraction(r["ratio"]) for r in panel["splits"]
                  if days[0] < r["date"] <= days[-1]}
        if not splits.keys() <= set(days):
            raise ValueError("Split outside the calendar")
        price = _metrics(days, bars, other, splits)
        if price["daily_gaps_over_one_bp"] != closes["price_returns"]["over_one_bp"]:
            raise ValueError("Inconsistent price-return discrepancies")
        if paired:
            adjusted = _metrics(days, bars, other)
    return price, adjusted


def impact(home, audit, gld_workbook=None):
    """Reproduce all price diagnostics before measuring source differences."""
    data = _read(audit)
    report = _json(data)
    if (type(report["schema"]) is not int or report["schema"] != 1
            or report["purpose"] != "historical_audit" or report["research_authorized"] is not False
            or report["funds"].keys() != STARTS.keys()):
        raise ValueError("Expected a read-only ten-ETF historical audit")
    start, through = (date.fromisoformat(report[k]) for k in ("start", "through"))
    _, days = _window(tuple(STARTS), start, through, report["through"])
    if (len(days) != report["expected_sessions"] or days[0] != report["start"]
            or days[-1] != report["through"]):
        raise ValueError("Unexpected audit calendar")
    groups = {}
    for symbol, row in report["funds"].items():
        groups.setdefault((row["snapshot"], row["reference"]), []).append(symbol)
    if {key for key, _ in groups} != report["captures"].keys():
        raise ValueError("Inconsistent audit captures")
    for key, capture in report["captures"].items():
        manifest = json.loads(_blob(home / "history" / "snapshots", key))
        symbols = {s for s, r in report["funds"].items() if r["snapshot"] == key}
        if (manifest["provider"] != "EODHD" or len(manifest["sources"]) != 1
                or set(manifest["sources"][0]["symbols"]) != symbols
                or manifest["sources"][0]["files"]["receipt.json"] != capture["receipt"]):
            raise ValueError("Inconsistent EODHD receipt or universe")
    objects = home / "history" / "objects"

    def panels(source):
        return json.loads(_blob(objects, source["normalized_sha256"]))

    funds = {}
    for (key, label), symbols in groups.items():
        kwargs = {}
        paired = label == "Marilux paired"
        if paired:
            kwargs.update(reference=report["marilux_snapshot"])
        elif label == "Marilux raw inventory":
            kwargs.update(inventory=report["inventory"])
        elif label == "GLD sponsor":
            if not gld_workbook or not report["gld_sha256"]:
                raise ValueError("Supply the GLD workbook pinned in the audit")
            kwargs.update(gld_workbook=gld_workbook, gld_sha256=report["gld_sha256"])
        elif label is not None:
            raise ValueError("Unknown price reference")
        review = diagnose_snapshot(home, key, symbols=symbols, start=start, through=through,
                                   all_differences=True, **kwargs)
        candidate = panels(review["candidate"])
        references = {}
        if paired:
            if review["reference"]["provider"] != "Marilux":
                raise ValueError("Expected paired Marilux prices")
            references = {s: p["bars"] for s, p in panels(review["reference"]).items()}
        elif label == "Marilux raw inventory":
            _, _, _, prices = _replay(home, report["inventory"], None)
            for (s, day), values in sorted(prices["raw"].items()):
                references.setdefault(s, []).append(dict(date=day, **values))
        elif label == "GLD sponsor":
            workbook = _read(gld_workbook)
            if digest(workbook) != report["gld_sha256"]:
                raise ValueError("GLD workbook changed")
            references["GLD"] = gld_prices(workbook)
        for symbol, check in review["funds"].items():
            row = report["funds"][symbol]
            if (check["adjustments"] is None or row["receipt"] != report["captures"][key]["receipt"]
                    or any(type(row[k]) is not type(v) or row[k] != v for k, v in price_summary(check).items())):
                raise ValueError(f"{symbol} price diagnostics differ from audit")
            price, adjusted = _compare(days, candidate[symbol], references.get(symbol), paired, check)
            funds[symbol] = dict(reference=label, compared=row["compared"], price=price, adjusted=adjusted)
    count = sum(f["price"] is not None for f in funds.values())
    summary = dict(price_funds=count, incomplete_price_funds=len(funds) - count,
                   adjusted_funds=sum(f["adjusted"] is not None for f in funds.values()))
    return dict(schema=1, purpose="price_impact", research_authorized=False, audit_sha256=digest(data),
                start=days[0], through=days[-1], expected_sessions=len(days), summary=summary, funds=funds,
                price_basis="EODHD splits applied to both raw closes, no distributions",
                adjusted_basis="Each vendor's adjusted closes", direction="EODHD minus reference")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--gld-workbook", type=Path)
    try:
        print(json_bytes(impact(**vars(parser.parse_args()))).decode(), end="")
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.error(f"Unable to replay price evidence ({exc})")


if __name__ == "__main__":
    main()
