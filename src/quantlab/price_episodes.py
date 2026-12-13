"""Group consecutive price-return disagreements and check direct endpoint observations."""

import argparse
import csv
from collections import defaultdict
from datetime import date
from fractions import Fraction
from pathlib import Path

from quantlab.bar_diagnostics import _HALF_CENT, _bp
from quantlab.codec import digest, json_bytes
from quantlab.history_compare import _window
from quantlab.history_sources import _json, _read
from quantlab.price_evidence import (
    _OTHER, _PRESS, _SIDES, _count, _match, _observations, _price, _rebuild, reconcile_bytes,
)


def _runs(fund, prior):
    group = fund["findings"].get("price_return_over_one_bp", {"examples": [], "count": 0})
    rows = group["examples"]
    closes = fund["closes"]
    expected = closes["price_returns"]["over_one_bp"] if closes else 0
    compared = closes["price_returns"]["compared"] if closes else 0
    if (not isinstance(rows, list) or _count(group["count"], len(prior)) != len(rows)
            or _count(expected, compared) != len(rows)):
        raise ValueError("Missing price intervals")
    last, run = None, []
    split_count = 0
    for row in rows:
        day = row["date"]
        if (day not in prior or row["prior"] != prior[day] or (last and day <= last)
                or any(not isinstance(row["closes"][k], list) or len(row["closes"][k]) != 2 for k in _SIDES)):
            raise ValueError("Expected chronological, adjacent session pairs")
        ratio = Fraction(1) if row["split"] is None else _price(row["split"])
        if row["split"] is not None:
            split_count += 1
            if ratio == 1 or not fund["adjustments"] or split_count > fund["adjustments"]["splits"]:
                raise ValueError("Inconsistent split")
        returns = {}
        for side in _SIDES:
            opening, closing = map(_price, row["closes"][side])
            returns[side] = ratio * closing / opening - 1
        gap = returns["candidate"] - returns["reference"]
        if (abs(gap) * 10000 <= 1 or row["over_one_bp"] is not True or row["gap_bp"] != _bp(gap, 2)
                or any(_bp(returns[k], 2) != row[k + "_bp"] for k in _SIDES)):
            raise ValueError("Interval gap disagrees with raw prices")
        if run and last != prior[day]:
            yield run
            run = []
        if run and any(run[-1][0]["closes"][k][1] != row["closes"][k][0] for k in _SIDES):
            raise ValueError("Inconsistent shared endpoint")
        run.append((row, gap, ratio))
        last = day
    if run:
        yield run


def _episode(symbol, run, quotes, used):
    first, last = run[0][0], run[-1][0]
    worst, _, _ = max(run, key=lambda item: abs(item[1]))
    shares = Fraction(1)
    points = [(first["prior"], {k: first["closes"][k][0] for k in _SIDES})]
    for row, _, ratio in run:
        shares *= ratio
        points.append((row["date"], {k: row["closes"][k][1] for k in _SIDES}))
    # The interior closes cancel. Summing daily gaps would lose the compounding term.
    candidate, reference = (shares * _price(points[-1][1][k]) / _price(points[0][1][k]) for k in _SIDES)
    endpoints = []
    for day, prices in points:
        observations = [_match(obs, prices) for obs in quotes.get((symbol, day), [])]
        if observations:
            used.add((symbol, day))
        common = set(_SIDES).intersection(*(o["matches"] for o in observations))
        endpoints.append(dict(date=day, prices=prices, observations=observations,
                              material=abs(_price(prices["candidate"]) - _price(prices["reference"])) > _HALF_CENT,
                              common_matches=sorted(common) if observations else None))
    residual = candidate - reference
    return dict(symbol=symbol, start=first["prior"], through=last["date"], intervals=len(run),
                peak_date=worst["date"], peak_gap_bp=worst["gap_bp"],
                compounded_gap_bp=_bp(residual, 2), cancels=residual == 0,
                residual_over_one_bp=abs(residual) * 10_000 > 1, endpoints=endpoints)


def investigate(audit, diagnostics, quotes=None, additional=None, *, archive=None, gld_workbook=None):
    """Require full diagnostics from one audited window. No inferred or corrected closes."""
    data = _read(audit)
    report = _json(data)
    if (type(report["schema"]) is not int or report["schema"] != 1 or report["purpose"] != "historical_audit"
            or report["research_authorized"] is not False):
        raise ValueError("Expected a read-only historical audit")
    blobs = [_read(path) for path in diagnostics]
    if archive is not None:
        for blob in blobs:
            _rebuild(archive, blob, gld_workbook, {})
    elif gld_workbook is not None:
        raise ValueError("Supply the archive with the GLD workbook")
    reviewed = reconcile_bytes(blobs)
    start, through = report["start"], report["through"]
    if (reviewed["inputs"]["diagnostics"] != report["price_inputs"]["diagnostics"]
            or reviewed["funds"].keys() != report["funds"].keys()
            or (start, through) != (reviewed["start"], reviewed["through"])):
        raise ValueError("Audit scope differs from diagnostics")
    _, days = _window(report["funds"], date.fromisoformat(start), date.fromisoformat(through), through)
    prior = dict(zip(days[1:], days))
    observed, seen, used = defaultdict(list), set(), set()
    inputs = reviewed["inputs"]
    for key, source, header in (("quotes", quotes, _PRESS), ("additional", additional, _OTHER)):
        if source is None:
            continue
        raw = _read(source)
        inputs[key] = digest(raw)
        for point, item in _observations(raw, header):
            identity = point, item["document_sha256"] or item["source"]
            if identity in seen:
                raise ValueError("Duplicate endpoint observation")
            seen.add(identity)
            observed[point].append(item)
    funds, episodes = {}, []
    for blob in blobs:
        diagnostic = _json(blob)
        source = diagnostic["reference"] or {}
        basis = None
        if source:
            if source["provider"] == "Marilux" and "inventory" in source:
                basis = "Marilux raw inventory"
                if source["inventory"] != report["inventory"]:
                    raise ValueError("Staged price inventory differs from audit")
            elif source["provider"] == "Marilux" and "snapshot" in source:
                basis = "Marilux paired"
                if source["snapshot"] != report["marilux_snapshot"]:
                    raise ValueError("Paired prices differ from audit")
            elif source["provider"] == "US GLD Historical Archive" and "workbook_sha256" in source:
                basis = "GLD sponsor"
                if source["workbook_sha256"] != report["gld_sha256"]:
                    raise ValueError("Sponsor workbook differs from audit")
            else:
                raise ValueError("Unknown price reference")
        for symbol, fund in diagnostic["funds"].items():
            row = report["funds"][symbol]
            if (basis != row["reference"] or digest(json_bytes(fund)) != row["diagnostic_sha256"]
                    or reviewed["funds"][symbol]["snapshot"] != row["snapshot"]
                    or reviewed["funds"][symbol]["candidate"] != "EODHD"):
                raise ValueError("Diagnostics differ from audit")
            groups = [_episode(symbol, run, observed, used) for run in _runs(fund, prior)]
            episodes.extend(groups)
            material = [p for g in groups for p in g["endpoints"] if p["material"]]
            funds[symbol] = None if fund["closes"] is None else dict(
                reference=basis, compared=fund["closes"]["price_returns"]["compared"], expected=len(prior),
                episodes=len(groups), cancels=sum(g["cancels"] for g in groups),
                residual_over_one_bp=sum(g["residual_over_one_bp"] for g in groups),
                intervals=sum(g["intervals"] for g in groups), material=len(material),
                observed=sum(bool(p["observations"]) for p in material),
                no_common_match=sum(p["common_matches"] == [] for p in material))
    summary = {k: sum(r[k] for r in funds.values() if r is not None)
               for k in ("episodes", "intervals", "material", "observed", "no_common_match", "cancels",
                         "residual_over_one_bp")}
    incomplete = sorted(s for s, f in funds.items() if not f or f["compared"] != f["expected"])
    return dict(schema=2, purpose="price_episodes", status="REVIEW", research_authorized=False,
                archive_replayed=archive is not None, incomplete_funds=incomplete,
                source_authentication="unverified", audit_sha256=digest(data), inputs=inputs,
                start=start, through=through, funds=funds, summary=summary,
                unused_quotes=sorted(observed.keys() - used),
                episodes=sorted(episodes, key=lambda r: (-abs(Fraction(r["peak_gap_bp"])), r["symbol"], r["start"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--gld-workbook", type=Path)
    parser.add_argument("--quotes", type=Path)
    parser.add_argument("--additional", type=Path)
    parser.add_argument("diagnostics", type=Path, nargs="+")
    try:
        result = investigate(**vars(parser.parse_args()))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, csv.Error) as exc:
        parser.error(str(exc))
    print(json_bytes(result).decode(), end="")


if __name__ == "__main__":
    main()
