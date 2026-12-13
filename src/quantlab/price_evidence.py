"""Review both closes behind opposite price returns. Never select or replace a price."""

import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile

from quantlab.bar_diagnostics import _HALF_CENT, _bp, _cent_value
from quantlab.codec import digest, json_bytes
from quantlab.data_verification import _day, _display
from quantlab.history import _blob
from quantlab.history_compare import _window, diagnose_snapshot
from quantlab.history_coverage import STARTS, panel_symbols
from quantlab.history_events import _KNOWN_SPLITS
from quantlab.history_sources import _json, _read

_PRESS = "symbol,date,close,change,source,pdf_sha256"
_OTHER = "symbol,date,close,basis,source,document_sha256"
_RECORDS = ("listing_close", "closing_auction", "consolidated_last", "corrected_close")
_SIDES = ("candidate", "reference")


def _price(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,20})?", value) or Fraction(value) <= 0:
        raise ValueError("Expected a positive decimal close")
    return Fraction(value)


def _observations(data, header):
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if rows.fieldnames != header.split(","):
        raise ValueError("Unexpected quote columns")
    for row in rows:
        if None in row or None in row.values():
            raise ValueError("Incomplete quote")
        symbol, day = row["symbol"], _day(row["date"])
        panel_symbols([symbol])
        price, url = row["close"], row["source"]
        _price(price)
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.query
                or re.search(r"\s", url)):
            raise ValueError("Use public HTTPS source links without credentials or query strings")
        if header == _PRESS:
            basis, sha, change = "reported_last", row["pdf_sha256"], row["change"]
            if not re.fullmatch(r"[+-]?[0-9]{1,12}\.[0-9]{2}", change) or not re.fullmatch(r"\d+\.\d{2}", price):
                raise ValueError("Expected cent precision for printed close and change")
        else:
            basis, sha, change = row["basis"], row["document_sha256"], None
            if basis not in (*_RECORDS, "secondary"):
                raise ValueError("Unsupported price basis")
        if (basis != "secondary" or sha) and not re.fullmatch("[a-f0-9]{64}", sha):
            raise ValueError("Expected document SHA-256")
        yield (symbol, day), dict(close=price, basis=basis, source=url, source_date=day,
                                  document_sha256=sha or None, change=change)


def _count(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("Invalid diagnostic count")
    return value


def _scope(fund, n):
    coverage, closes = fund["coverage"], fund["closes"]
    if ("reference" in coverage) != (closes is not None):
        raise ValueError("Reference coverage and price comparison disagree")
    usable = _count(coverage["candidate"]["usable_sessions"], n)
    actions = fund["adjustments"]
    if actions is not None:
        checked = _count(actions["checked"], max(0, usable - 1))
        if checked < 2 * usable - n - 1:
            raise ValueError("Impossible action interval coverage")
        _count(actions["splits"], n)
        if not re.fullmatch("[a-f0-9]{64}", actions["actions_sha256"]):
            raise ValueError("Missing action identity")
    if closes is None:
        return 0
    other = _count(coverage["reference"]["usable_sessions"], n)
    compared = _count(closes["compared"], min(usable, other))
    returns = closes["price_returns"]
    intervals = _count(returns["compared"], max(0, compared - 1))
    # Two sets must intersect by at least a+b-n sessions. Each missing
    # session can eliminate at most two consecutive return comparisons.
    if compared < usable + other - n or intervals < 2 * compared - n - 1:
        raise ValueError("Impossible price overlap")
    if closes["split_basis"] != ("unadjusted" if actions is None else "candidate_reported"):
        raise ValueError("Split basis differs from candidate action evidence")
    return _count(returns["direction_flips"], intervals)


def _flips(fund, prior, sessions_hash):
    if (type(fund["schema"]) is not int or fund["schema"] != 2
            or fund["purpose"] != "bar_diagnostics_only" or fund["research_authorized"] is not False
            or fund["example_limit"] is not None or fund["sessions_sha256"] != sessions_hash):
        raise ValueError("Require complete schema 2 diagnostics for the same XNYS window")
    group = fund["findings"].get("price_return_direction_flip", {})
    examples = group.get("examples", [])
    expected = _scope(fund, len(prior) + 1)
    if (not isinstance(examples, list) or len(examples) != expected
            or _count(group.get("count", 0), len(prior)) != expected):
        raise ValueError("Missing direction reversals")
    seen = set()
    for item in examples:
        day = item["date"]
        if (day in seen or day not in prior or item["prior"] != prior[day] or item["direction_flip"] is not True
                or any(not isinstance(item["closes"][k], list) or len(item["closes"][k]) != 2 for k in _SIDES)):
            raise ValueError("Expected unique adjacent reversals")
        seen.add(day)
        ratio = _price(item["split"]) if item["split"] is not None else Fraction(1)
        if item["split"] is not None and (ratio == 1 or not fund["adjustments"] or not fund["adjustments"]["splits"]):
            raise ValueError("Unsubstantiated split on a reversal")
        (a, b), (c, d) = [tuple(_price(p) for p in item["closes"][k]) for k in _SIDES]
        left, right = b * ratio / a - 1, d * ratio / c - 1
        if (ratio <= 0 or left * right >= 0 or (_cent_value(b) * ratio - _cent_value(a)) *
                (_cent_value(d) * ratio - _cent_value(c)) >= 0):
            raise ValueError("Reported reversal inconsistent with prices")
        values = dict(gap_bp=_bp(left - right, 2), candidate_bp=_bp(left, 2), reference_bp=_bp(right, 2))
        if (any(item[key] != value for key, value in values.items())
                or item["over_one_bp"] is not (abs(left - right) * 10000 > 1)):
            raise ValueError("Reversal returns disagree with the reported closes")
        yield dict(prior=prior[day], date=day, split=item["split"], closes=item["closes"], **values,
                   candidate_with_reference_prior_bp=_display((b * ratio / c - 1) * 10_000),
                   candidate_with_reference_current_bp=_display((d * ratio / a - 1) * 10_000))


def _match(obs, prices):
    # A prior derived from two rounded numbers has twice the rounding uncertainty.
    allowance = 2 * _HALF_CENT if obs["basis"] == "implied_prior" else _HALF_CENT
    hits = [k for k in _SIDES if abs(_price(obs["close"]) - _price(prices[k])) <= allowance]
    return dict(obs, matches=hits, tolerance_usd="0.01" if allowance > _HALF_CENT else "0.005")


def _signed_moves(result, actions):
    """Compare the signed change and both prices together. Never count secondary votes."""
    points = {(p["symbol"], p["date"]): p for p in result["endpoints"]}
    counts = Counter()
    for row in result["intervals"]:
        symbol, day = row["symbol"], row["date"]
        prior, current = (points[symbol, d] for d in (row["prior"], day))
        printed = [o for o in current["observations"] if o["basis"] == "reported_last"]
        verdict = "no_signed_quote"
        if actions[symbol] is None or day in actions[symbol] or day in _KNOWN_SPLITS.get(symbol, {}):
            verdict = "action_or_missing_ledger"
        elif printed:
            hits = set(_SIDES)
            for quote in printed:
                delta = Fraction(quote["change"])
                for side, (a, b) in row["closes"].items():
                    move = _price(b) - _price(a)
                    if (side not in quote["matches"] or move * delta <= 0
                            or abs(move - delta) > _HALF_CENT
                            or abs(_price(quote["close"]) - delta - _price(a)) > 2 * _HALF_CENT):
                        hits.discard(side)
            for point in (prior, current):
                for obs in point["observations"]:
                    if obs["basis"] in (*_RECORDS, "reported_last"):
                        hits.intersection_update(obs["matches"])
            verdict = hits.pop() if len(hits) == 1 else "inconclusive"
        row["signed_move_match"] = verdict
        counts[verdict] += 1
    result["summary"]["signed_move_matches"] = dict(counts)


def _rebuild(home, data, workbook, actions):
    report = _json(data)
    source = report["reference"] or {}
    args = {}
    if "workbook_sha256" in source:
        if workbook is None:
            raise ValueError("Supply the pinned GLD workbook for archive replay")
        args.update(gld_workbook=workbook, gld_sha256=source["workbook_sha256"])
    elif "inventory" in source:
        args["inventory"] = source["inventory"]
    elif "snapshot" in source:
        args["reference"] = source["snapshot"]
    rebuilt = diagnose_snapshot(home, report["candidate"]["snapshot"], symbols=list(report["funds"]),
                                start=date.fromisoformat(report["start"]), through=date.fromisoformat(report["through"]),
                                all_differences=True, schema=2, **args)
    if json_bytes(rebuilt) != data:
        raise ValueError("Price diagnostic differs from archived captures")
    panels = json.loads(_blob(home / "history" / "objects", rebuilt["candidate"]["normalized_sha256"]))
    for symbol in rebuilt["funds"]:
        panel = panels[symbol]
        actions[symbol] = (None if panel["actions"] == "missing" else
                           {r["date"] for k in ("dividends", "splits") for r in panel[k]})
    return data


def reconcile(diagnostics, *, quotes=None, additional=None, archive=None, gld_workbook=None):
    """Pin supplied reports. Compare transcribed market tables and optional external closes."""
    raw = (_read(path) for path in diagnostics)
    if archive is None:
        if gld_workbook is not None:
            raise ValueError("Use --gld-workbook with --archive")
        return reconcile_bytes(raw, quotes=quotes, additional=additional)
    actions = {}
    checked = (_rebuild(archive, data, gld_workbook, actions) for data in raw)
    return _reconcile_bytes(checked, quotes=quotes, additional=additional, archived_actions=actions)


def reconcile_bytes(diagnostics, *, quotes=None, additional=None):
    """Accept canonical diagnostic bytes directly during a replay without staging a copy."""
    return _reconcile_bytes(diagnostics, quotes=quotes, additional=additional, archived_actions=None)


def _reconcile_bytes(diagnostics, *, quotes, additional, archived_actions):
    funds, endpoints, intervals, hashes, changes = {}, {}, [], [], {}
    window = None
    for data in diagnostics:
        report = _json(data)
        hashes.append(digest(data))
        if (type(report["schema"]) is not int or report["schema"] != 2 or report["research_authorized"] is not False
                or report["purpose"] != "bar_diagnostics_only" or report["calendar"] != "XNYS"):
            raise ValueError("Require schema 2 history diagnose reports")
        bounds = _day(report["start"]), _day(report["through"])
        if window is None:
            window = bounds
            _, days = _window(report["funds"], *(date.fromisoformat(s) for s in bounds), bounds[1])
            prior = dict(zip(days[1:], days))
            sessions_hash = digest(json_bytes(days))
        if bounds != window:
            raise ValueError("Use one common window")
        for symbol in panel_symbols(report["funds"]):
            if symbol in funds:
                raise ValueError("Duplicate fund across reports")
            fund = report["funds"][symbol]
            if (bounds[0] < STARTS[symbol].isoformat() or (fund["start"], fund["through"]) != window
                    or _count(fund["expected_sessions"], len(days)) != len(days)):
                raise ValueError("Fund window differs from diagnostic window")
            flips = list(_flips(fund, prior, sessions_hash))
            other = report["reference"]
            if ((other is None) != (fund["closes"] is None)
                    or (other is not None and (not other.get("provider")
                        or other.get("snapshot") == report["candidate"]["snapshot"]))
                    or not report["candidate"]["provider"]
                    or not re.fullmatch("[a-f0-9]{64}", report["candidate"]["snapshot"])):
                raise ValueError("Missing reference identity")
            funds[symbol] = dict(candidate=report["candidate"]["provider"], snapshot=report["candidate"]["snapshot"],
                                 reference=other["provider"] if other else None, diagnostic_sha256=hashes[-1],
                                 limitations=fund["limitations"], reversals=len(flips) if other else None,
                                 compared=fund["closes"]["compared"] if other else None)
            for row in flips:
                intervals.append(dict(symbol=symbol, **row))
                if (row["split"] is None and fund["adjustments"] is not None
                        and row["date"] not in _KNOWN_SPLITS.get(symbol, {})
                        and not fund.get("possible_reimport")
                        and (archived_actions is None or row["date"] not in archived_actions[symbol])):
                    changes[symbol, row["date"]] = row["prior"]
                for i, day in enumerate((row["prior"], row["date"])):
                    prices = {k: row["closes"][k][i] for k in _SIDES}
                    material = abs(_price(prices["candidate"]) - _price(prices["reference"])) > _HALF_CENT
                    point = endpoints.setdefault((symbol, day), dict(symbol=symbol, date=day, prices=prices,
                                                                     material=material, affected=[]))
                    if prices != point["prices"]:
                        raise ValueError("Inconsistent close on a shared endpoint")
                    point["affected"].append(row["date"])
    if not funds:
        raise ValueError("Supply at least one diagnostic")
    quoted = defaultdict(list)
    inputs = dict(diagnostics=sorted(hashes))
    seen, unused = set(), []
    for path, header, label in ((quotes, _PRESS, "quotes"), (additional, _OTHER, "additional")):
        if path is None:
            continue
        data = _read(path)
        inputs[label] = digest(data)
        for key, row in _observations(data, header):
            identity = key, row["basis"], row["document_sha256"] or row["source"]
            if identity in seen:
                raise ValueError("Duplicate source observation")
            seen.add(identity)
            if key not in endpoints:
                unused.append(key)
                continue
            quoted[key].append(row)
            if header == _PRESS and key in changes:
                close = format(_price(row["close"]) - Fraction(row["change"]), ".2f")
                _price(close)
                quoted[key[0], changes[key]].append(dict(row, basis="implied_prior", close=close))

    for key, point in endpoints.items():
        observations = [_match(o, point["prices"]) for o in quoted[key]]
        bases = {o["basis"] for o in observations}
        tier = next((label for label, kinds in (
            ("primary_claim", _RECORDS), ("printed", ("reported_last",)),
            ("inferred", ("implied_prior",)), ("secondary", ("secondary",)),
        ) if bases.intersection(kinds)), "missing")
        matched = [set(o["matches"]) for o in observations]
        point.update(observations=observations, tier=tier,
                     no_common_match=bool(matched and not set.intersection(*matched)),
                     missing_records=[k for k in _RECORDS if k not in bases])
    tiers = Counter(p["tier"] for p in endpoints.values() if p["material"])
    for item in intervals:
        points = [endpoints[item["symbol"], d] for d in (item["prior"], item["date"])]
        item["material_dates"] = [p["date"] for p in points if p["material"]]
        item["both_direct"] = all(p["tier"] in ("primary_claim", "printed") for p in points)
    result = dict(schema=1, purpose="price_direction_evidence", status="REVIEW", research_authorized=False,
                source_authentication="unverified", start=window[0], through=window[1],
                inputs=inputs, funds=funds, unused_quotes=sorted(unused),
                summary=dict(reversals=len(intervals), unique_endpoints=len(endpoints),
                             material_endpoints=sum(tiers.values()), material_by_tier=dict(tiers),
                             both_direct=sum(i["both_direct"] for i in intervals)),
                intervals=sorted(intervals, key=lambda r: (-abs(Fraction(r["gap_bp"])), r["symbol"], r["date"])),
                endpoints=[endpoints[k] for k in sorted(endpoints)])
    if archived_actions is not None:
        result.update(schema=2, diagnostics_replayed=True)
        _signed_moves(result, archived_actions)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnostics", type=Path, nargs="+")
    parser.add_argument("--quotes", type=Path)
    parser.add_argument("--additional", type=Path)
    parser.add_argument("--archive", type=Path, help="Rebuild the diagnostics from this QL_HOME and check signed moves")
    parser.add_argument("--gld-workbook", type=Path)
    try:
        result = reconcile(**vars(parser.parse_args()))
    except (BadZipFile, ValueError, KeyError, IndexError, TypeError, AttributeError, ZeroDivisionError,
            OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(json_bytes(result).decode(), end="")


if __name__ == "__main__":
    main()
