"""Read-only sensitivity audit of a saved fixed-universe momentum run."""
import argparse
import ctypes
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

from quantlab import archive_engine, archive_matrix, rotation_dates, world_quality
from quantlab import world_clean_dataset as clean, world_trade_dates as dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_eligibility import _split
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.explore_variants import _folder
from quantlab.historian import require


def _paths(close, adjusted, cash, split, baseline):
    require(all(a.shape == close.shape and np.isfinite(a).all()
                for a in (close, adjusted, cash, split)) and
            (close > 0).all() and (adjusted > 0).all() and (split > 0).all()
            and (cash >= 0).all() and not np.any((cash != 0) & (split != 1)),
            "Invalid prices or overlapping actions")
    basis = close[:-1] / split[1:]
    require((basis > cash[1:]).all(), "Invalid distribution basis")
    economic = (close[1:] + cash[1:]) / basis - 1
    require(economic.shape == baseline.shape and
            np.allclose(economic, baseline, rtol=1e-12, atol=2e-15),
            "Economic returns differ from saved matrix")
    # Preserve the exact saved floats off cash dates, including split dates.
    backward = np.where(cash[1:] > 0, close[1:] / (basis - cash[1:]) - 1, baseline)
    vendor = adjusted[1:] / adjusted[:-1] - 1
    return backward, vendor


def _extract(db, days, symbols, base):
    col = {s: j for j, s in enumerate(symbols)}
    row = {s: i for i, s in enumerate(days)}
    shape = (len(days), len(symbols))
    cash, split = np.zeros(shape), np.ones(shape)
    for table, fields, array in (("distributions", "original_amount, currency", cash),
                                 ("splits", "terms, NULL", split)):
        seen = set()
        for code, day, value, currency in db.execute(f"""
            SELECT r.code, a.ex_date::VARCHAR, {fields} FROM {table} a JOIN receipts r USING(id)
            WHERE r.market='US' AND r.code IN (SELECT unnest(?))
            AND a.ex_date > ? AND a.ex_date <= ?
        """, [symbols, days[0], days[-1]]).fetchall():
            require(day in row and (code, day) not in seen, "Duplicate or off-calendar action")
            seen.add((code, day))
            if array is cash:
                require(currency == "USD" and value is not None and value > 0, "Invalid USD cash")
                array[row[day], col[code]] = float(value)
            else:
                array[row[day], col[code]] = float(_split(value))
    data = db.execute("""
        SELECT r.code, p.session, p.close_price::DOUBLE AS price, p.adjusted_close::DOUBLE AS adj
        FROM prices p JOIN receipts r USING(id)
        WHERE r.market='US' AND r.code IN (SELECT unnest(?)) AND p.session BETWEEN ? AND ?
          AND (p.close_price > 0 OR p.adjusted_close > 0)
        ORDER BY r.code, p.session
    """, [symbols, days[0], days[-1]]).fetchnumpy()
    require(len(data["code"]) == len(days)*len(symbols)
            and all(not np.ma.is_masked(a) for a in data.values())
            and np.array_equal(data["code"], np.repeat(symbols, len(days)))
            and np.array_equal(data["session"].astype("datetime64[D]"),
                               np.tile(np.array(days, dtype="datetime64[D]"), len(symbols))),
            "Price rows do not match frozen calendar and symbols")
    close = data["price"].reshape(shape, order="F")
    backward, vendor = _paths(close,
                              data["adj"].reshape(shape, order="F"), cash, split, base)
    largest = []
    gaps = np.log1p(backward)-np.log1p(base)
    for j in np.argsort(-abs(gaps).max(axis=0), kind="stable")[:10]:
        i = int(np.argmax(abs(gaps[:, j])))
        if gaps[i, j] != 0:
            largest.append(dict(symbol=symbols[j], date=days[i+1], cash=float(cash[i+1,j]),
                                prior_close=float(close[i,j]), close=float(close[i+1,j]),
                                economic=float(base[i,j]), backward=float(backward[i,j])))
    names = dict(db.execute("""
        SELECT code, name FROM listings WHERE market='US' AND addressable
        AND code IN (SELECT unnest(?))
    """, [symbols]).fetchall())
    return backward, vendor, int(np.count_nonzero(cash)), int(np.count_nonzero(split != 1)), largest, names


def _verified(db, quality, packet, symbols, base):
    require(quality["report_version"] == world_quality.VERSION and
            quality["research_authorized"] is False, "Unsupported quality report")
    checkpoint = dates.verified_checkpoint(db, quality)
    lineage, _ = world_quality.receipt_lineage(db, through=checkpoint["responses"])
    checkpoint["receipt_lineage_sha256"] = lineage
    require(lineage == quality["checkpoint"]["receipt_lineage_sha256"] and
            packet["source"] == dict(checkpoint=checkpoint, pin=None), "Mismatched source")
    return _extract(db, packet["days"], symbols, base)


def extract(database, quality, packet, symbols, base):
    # Clone onto the Mac temporary volume without a full database copy or writer contention.
    with TemporaryDirectory(prefix="ql-audit-") as tmp:
        copy = Path(tmp)/"snapshot.duckdb"
        with duckdb.connect(str(database), read_only=True, config=clean.CONFIG):
            require(not Path(str(database)+".wal").exists(), "Wait for maintenance")
            clone = ctypes.CDLL(None, use_errno=True).clonefile
            require(clone(os.fsencode(database), os.fsencode(copy), 0) == 0,
                    "An APFS clone is required")
        report = world_quality.read_snapshot(quality)["report"]
        with duckdb.connect(str(copy), read_only=True, config=clean.CONFIG) as db:
            return _verified(db, report, packet, symbols, base)


def load(root, key):
    saved = archive_matrix._get(_folder(root/"archive-runs"), key)
    plan = saved["plan"]
    symbols, spec = plan["symbols"], plan["settings"]
    packet, base = archive_matrix._load(_folder(root/"archive-matrices"), plan["matrix"], symbols)
    require(packet["creator"] == saved["creator"] and saved["creator"]["dirty"] is False
            and packet["research_authorized"] is False and saved["research_authorized"] is False
            and all(spec[k] == v for k, v in packet["window"].items())
            and set(spec) == {"start_year", "end_year", "frequency", "fee_bp", "lookback", "top_n"}
            and 0 < spec["top_n"] < len(symbols), "Expected a frozen momentum run")
    result = archive_engine.run(packet["days"], symbols, base, spec)
    require(digest(json_bytes(dict(saved, result=result))) == key, "Saved run did not replay")
    return packet, base, plan, result


def ranks(days, returns, spec):
    width = spec["lookback"]
    entry = days.index(rotation_dates.entry(spec))
    schedule = {}
    for i in range(entry, len(days)):
        if days[i][:7] == days[i-1][:7]:
            continue
        if spec["frequency"] == "quarterly" and days[i][5:7] not in ("01", "04", "07", "10"):
            continue
        scores = np.log1p(returns[i-width-1:i-1]).sum(axis=0)
        schedule[i] = np.argsort(-scores.round(12), kind="stable")
    return schedule


def fixed_path(returns, schedule, spec):
    """Keep entry targets fixed but mark holdings and charge drift-dependent fees anew."""
    holdings = np.zeros(returns.shape[1])
    k = spec["top_n"]
    entry = min(schedule)
    path = []
    for i in range(entry, len(returns)+1):
        if i > entry:
            holdings *= 1 + returns[i-1]
        if i in schedule:
            weights = np.zeros_like(holdings)
            weights[schedule[i][:k]] = 1/k
            holdings, _, _ = archive_engine._trade(holdings, weights, spec["fee_bp"]/10000, i == entry)
        path.append(float(holdings.sum()))
    return path


def _changes(days, symbols, before, after, k):
    changed, replacements, moved, max_move = [], 0, 0, 0
    for i, original in before.items():
        revised = after[i]
        diff = np.abs(np.argsort(original) - np.argsort(revised))
        moved += int(np.count_nonzero(diff))
        max_move = max(max_move, int(diff.max()))
        old, new = set(original[:k]), set(revised[:k])
        if old != new:
            replacements += len(old-new)
            changed.append(dict(date=days[i], removed=sorted(symbols[j] for j in old-new),
                                added=sorted(symbols[j] for j in new-old)))
    return dict(fills=len(before), changed_fills=len(changed), replaced_slots=replacements,
                total_slots=k*len(before), changed_ranks=moved, largest_rank_move=max_move,
                changes=changed)


def _accounts(result, original):
    accounts = result["accounts"]
    delta = {name: {key: value-original["accounts"][name][key] for key, value in metrics.items()}
             for name, metrics in accounts.items()}
    gaps = {name: accounts["strategy"]["cagr"]-accounts[name]["cagr"]
            for name in ("reset", "hold")}
    return dict(accounts=accounts, change=delta, strategy_cagr_minus_control=gaps)


def _name_flags(names):
    # A positive name match prompts identity review. An unmatched name proves nothing.
    return {s for s, name in names.items()
            if re.search(r"\b(?:ETNs?|exchange[- ]traded notes?)\b", name or "", re.I)}


def compare(days, plan, base, original, alternatives, instruments, names):
    spec, symbols = plan["settings"], plan["symbols"]
    k = spec["top_n"]
    before = ranks(days, base, spec)
    require(len(before) == original["fills"] and np.allclose(
        fixed_path(base, before, spec), original["wealth"]["strategy"], rtol=1e-12, atol=1e-9),
        "Rank schedule does not reproduce the original ledger")
    output = dict(primary=_accounts(original, original), alternatives={}, exclusions={})
    entry = min(before)
    for name, matrix in alternatives.items():
        result = archive_engine.run(days, symbols, matrix, spec)
        after = ranks(days, matrix, spec)
        require(np.allclose(fixed_path(matrix, after, spec), result["wealth"]["strategy"],
                            rtol=1e-12, atol=1e-9), "Alternative holdings do not reconcile")
        locked = fixed_path(matrix, before, spec)[-1]
        marks = locked-original["accounts"]["strategy"]["ending_wealth"]
        selection = result["accounts"]["strategy"]["ending_wealth"]-locked
        gap = (np.expm1(np.log1p(matrix[entry:]).sum(axis=0)) -
               np.expm1(np.log1p(base[entry:]).sum(axis=0))) * 10000
        output["alternatives"][name] = dict(
            **_accounts(result, original), ranking=_changes(days, symbols, before, after, k),
            ending_dollars_from_marks=marks, ending_dollars_from_reselection=selection,
            median_absolute_fund_gap_bp=float(np.median(abs(gap))),
            largest_fund_gaps_bp=[dict(code=symbols[j], gap=float(gap[j]))
                                  for j in np.argsort(-abs(gap), kind="stable")[:10]])
    # These exclusions change the investable universe. They cannot isolate an action error.
    warnings = {item["code"]: item["warnings"] for item in instruments if item["state"] == "READY"}
    flagged = _name_flags(names)
    for label, prefix in (("empty_splits", "Empty splits response"),
                          ("empty_dividends", "Empty div response"),
                          ("backward_only", "Only backward discounting"),
                          ("any_warning", ""), ("explicit_etn_name", None)):
        excluded = flagged if prefix is None else {
            s for s in symbols if any(w.startswith(prefix) for w in warnings[s])}
        keep = [i for i, s in enumerate(symbols) if s not in excluded]
        kept = set(keep)
        exposure = sum(sum(j not in kept for j in order[:k]) for order in before.values())
        scenario = dict(remaining=len(keep), excluded_original_slots=int(exposure))
        if label == "explicit_etn_name":
            scenario["review_names"] = {s: names[s] for s in symbols if s in flagged}
        if len(keep) <= k:
            scenario["skipped"] = "Insufficient funds for a selective top-N comparison"
        else:
            reduced = archive_engine.run(days, [symbols[i] for i in keep], base[:, keep], spec)
            scenario.update(_accounts(reduced, original))
        if label == "empty_dividends" and len(keep) > k:
            impacts = []
            for j, code in enumerate(symbols):
                if j in kept:
                    continue
                slots = sum(int(j in order[:k]) for order in before.values())
                if not slots:
                    continue
                without = archive_engine.run(days, symbols[:j]+symbols[j+1:], np.delete(base, j, 1), spec)
                impact = without["accounts"]["strategy"]["cagr"]-original["accounts"]["strategy"]["cagr"]
                impacts.append(dict(code=code, slots=slots, cagr_change_without=impact))
            scenario["individual_removals"] = sorted(impacts, key=lambda x: -abs(x["cagr_change_without"]))
        output["exclusions"][label] = scenario
    return output


def audit(root, key, database, quality):
    packet, base, plan, result = load(root, key)
    backward, vendor, cash, splits, largest, names = extract(database, quality, packet, plan["symbols"], base)
    report = compare(packet["days"], plan, base, result,
                     dict(backward=backward, vendor=vendor), packet["instruments"], names)
    for item in report["exclusions"]["empty_dividends"].get("individual_removals", []):
        item["listing_name"] = names[item["code"]]
    return dict(schema=1, research_authorized=False, retrospective=True, receipt=key,
                matrix=plan["matrix"], settings=plan["settings"], funds=len(plan["symbols"]),
                checkpoint=packet["source"]["checkpoint"], cash_events=cash, split_events=splits,
                largest_event_per_fund_top_ten=largest, **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--database", type=Path, default=dates.DEFAULT_DATABASE)
    parser.add_argument("--quality", type=Path, default=dates.DEFAULT_QUALITY)
    args = parser.parse_args()
    print(json.dumps(audit(args.root, args.receipt, args.database, args.quality),
                     allow_nan=False, sort_keys=True, indent=2))
