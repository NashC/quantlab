"""Supplement a completed ten-ETF day with one rotating pair of EODHD action responses."""
import argparse
import json
import os
import shutil
import sys
from bisect import bisect_left
from datetime import date
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect as c
import daily
import daily_audit as audit
import universe

ROTATION = ("IEF",) + tuple(s for s in universe.SYMBOLS if s not in (*c.SYMBOLS, "IEF"))
LEGACY = "3794711e94423cb09c981cf6af8665bec80169fe8468ac5cecd282b0cd93bb5a"
KINDS = ("div", "splits")


def _read(path):
    return json.loads(audit._file(path), object_pairs_hook=c._unique_fields)


def _item(symbol, kind, raw, dates, received, attempts, previous, *, legacy=False):
    rows = json.loads(raw, object_pairs_hook=c._unique_fields)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise c.Reject("Invalid supplemental action payload")
    if any(row.get("symbol", symbol) not in (symbol, symbol + ".US")
           for row in rows):
        raise c.Reject("Supplemental action symbol mismatch")
    data = c.normalize(raw, kind, dates, dates[-1], include_dates=True)
    revision = audit.revision(previous, f"{symbol}-{kind}.json", kind, data, dates, legacy=legacy)
    return dict(sha256=c.sha(raw), first=dates[0], through=dates[-1], received=received,
                attempts=attempts, rows=len(data), revision=revision)


def _receipt(folder, symbol, previous, items, completed, code):
    day = folder.parent.parent / "days" / folder.name
    meta = _read(day / "receipt.json")
    name = f"{symbol}-eod.json"
    if (audit._file(day / name) != audit._file(folder / name)
            or c.sha(audit._file(folder / name)) != meta["files"][name]["sha256"]):
        raise c.Reject("Supplemental price evidence differs from daily batch")
    files = {name: meta["files"][name], **items}
    flags = sorted(name for name, item in files.items() if item["revision"]["review"])
    return dict(source="EODHD", purpose="rotating_actions", code=code, today=folder.name, symbol=symbol,
                sessions=meta["sessions"], daily_receipt_sha256=c.sha(audit._file(day / "receipt.json")),
                previous=previous.name if previous else None, files=files, flags=flags,
                status="review" if flags else "collected", completed=completed)


def _history(root, quota):
    directory = root / "actions"
    if not directory.is_dir() or directory.is_symlink():
        raise c.Reject("Missing supplemental state")
    first = audit._file(directory / "start.txt")
    start = date.fromisoformat(first.decode().strip())
    today = c.now().astimezone(c.NY).date()
    if first != f"{start}\n".encode() or not date(2026, 1, 1) <= start <= today:
        raise c.Reject("Invalid supplemental activation")
    prior, reviews, completed, failed = {}, {}, {}, []
    index = {p.name for p in directory.glob("index-*.json")}
    for folder in sorted(p for p in directory.iterdir() if p.name not in index):
        if folder.name == "start.txt":
            continue
        day = date.fromisoformat(folder.name)
        if (not start <= day <= today or str(day) != folder.name or folder.is_symlink()
                or not folder.is_dir() or not audit.trading_dates(day)):
            raise c.Reject("Invalid supplemental day")
        if (folder / "receipt.json").is_symlink():
            raise c.Reject("Invalid supplemental receipt")
        if not (folder / "receipt.json").exists():
            failure = folder / "failure.json"
            if failure.is_symlink():
                raise c.Reject("Invalid supplemental failure marker")
            if failure.exists():
                marker = _read(failure)
                if (not isinstance(marker, dict) or set(marker) != {"symbol", "error"}
                        or marker["symbol"] != ROTATION[len(completed) % len(ROTATION)]
                        or not isinstance(marker["error"], str) or not marker["error"].isidentifier()):
                    raise c.Reject("Invalid supplemental failure marker")
            failed.append(folder.name)
            continue
        symbol = ROTATION[len(completed) % len(ROTATION)]
        previous = prior.get(symbol)
        receipt = _read(folder / "receipt.json")
        began = audit._timestamp(_read(folder / "started.json")["started"])
        end = audit._timestamp(receipt["completed"])
        primary = _read(root / "days" / folder.name / "receipt.json")
        if not (audit._timestamp(primary["completed"]) <= began <= end < audit.window(day)[1]
                and end <= c.now()):
            raise c.Reject("Invalid supplemental timing")
        items, cursor, last = {}, bisect_left(quota.times, began), began
        for kind in KINDS:
            name = f"{symbol}-{kind}.json"
            entry = receipt["files"][name]
            attempts = [audit._timestamp(t) for t in entry["attempts"]]
            received = audit._timestamp(entry["received"])
            if (not 1 <= len(attempts) <= 3 or not last <= attempts[0] <= attempts[-1] <= received <= end
                    or quota.times[cursor:cursor + len(attempts)] != attempts):
                raise c.Reject("Invalid supplemental quota evidence")
            cursor += len(attempts)
            last = received
            items[name] = _item(symbol, kind, audit._file(folder / name), primary["sessions"],
                                entry["received"], entry["attempts"], previous, legacy=receipt["code"] == LEGACY)
        code = receipt["code"]
        if code != c.sha(Path(__file__).read_bytes()):
            versions = root / "versions"
            if not versions.is_dir():
                versions = Path(__file__).with_name("versions")
            if (len(code) != 64 or bytes.fromhex(code).hex() != code
                    or c.sha(audit._file(versions / f"{code}.py")) != code):
                raise c.Reject("Missing supplemental code history")
        expected = _receipt(folder, symbol, previous, items, receipt["completed"], code)
        if (receipt != expected or cursor < len(quota.times) and quota.times[cursor] < end
                or {p.name for p in folder.iterdir()} != set(expected["files"]) | {"receipt.json", "started.json"}):
            raise c.Reject("Invalid supplemental receipt")
        if code != LEGACY:
            seal = f"index-{folder.name}.json"
            if seal not in index or _read(directory / seal) != audit._evidence(folder):
                raise c.Reject("Missing or changed supplemental receipt index")
            index.remove(seal)
        completed[folder.name] = symbol
        prior[symbol] = folder
        if receipt["flags"]:
            reviews[folder.name] = receipt["flags"]
    if index:
        raise c.Reject("Orphan supplemental receipt index")
    return dict(start=str(start), completed=completed, failed=failed, review=reviews,
                next_symbol=ROTATION[len(completed) % len(ROTATION)]), prior


def verify(root):
    audit.verify(root)
    return _history(root, c.Quota(root, None))[0]


def run(root):
    with c.account(root) as quota:
        clock = c.now()
        today = clock.astimezone(c.NY).date()
        start, cutoff = audit.window(today)
        if not start <= clock < cutoff or not audit.trading_dates(today):
            return "outside collection window"
        daily.check_activation(root, today)
        day = root / "days" / str(today)
        if audit.latest(root, today, quota) != day:
            return "no completed primary batch"
        history, prior = _history(root, quota)
        folder = root / "actions" / day.name
        if folder.exists():
            if day.name in history["completed"]:
                return "already collected"
            raise c.Reject("Interrupted supplemental batch")
        if quota.status()["remaining"] < len(KINDS):
            return "insufficient remaining quota"
        quota.preflight(len(KINDS), cutoff)
        if shutil.disk_usage(root).free < 5 * 2**30:
            raise c.Reject("Less than 5 GiB available")
        key = c.token()
        symbol = history["next_symbol"]
        previous = prior.get(symbol)
        dates = _read(day / "receipt.json")["sessions"]
        last = c.now()
        if not clock <= last < cutoff:
            raise c.Reject("Invalid supplemental start time")
        c.ensure_directory(folder)
        c.write(folder / "started.json", dict(started=last.isoformat()))
        try:
            name = f"{symbol}-eod.json"
            c.write(folder / name, audit._file(day / name))
            items = {}
            for i, kind in enumerate(KINDS):
                name = f"{symbol}-{kind}.json"
                before = len(quota.times)
                raw = c.fetch(quota, symbol, kind, dates[0], dates[-1], key, cutoff,
                              remaining=len(KINDS) - i, not_before=last)
                last = c.now()
                if not quota.times[-1] <= last < cutoff:
                    raise c.Reject("Invalid supplemental response time")
                attempts = [stamp.isoformat() for stamp in quota.times[before:]]
                items[name] = _item(symbol, kind, raw, dates, last.isoformat(), attempts, previous)
                c.write(folder / name, raw)
            end = c.now()
            if not last <= end < cutoff:
                raise c.Reject("Invalid supplemental completion time")
            receipt = _receipt(folder, symbol, previous, items, end.isoformat(), c.sha(Path(__file__).read_bytes()))
            c.write(folder / "receipt.json", receipt)
            c.write(folder.parent / f"index-{folder.name}.json", audit._evidence(folder))
        except (OSError, ValueError, c.Reject, KeyError, TypeError) as exc:
            if not (folder / "receipt.json").exists():
                c.write(folder / "failure.json", dict(error=type(exc).__name__, symbol=symbol))
            raise
        return receipt["status"]


def prepare(root):
    with c.account(root) as quota:
        clock = c.now()
        today = clock.astimezone(c.NY).date()
        daily.check_activation(root, today)
        audit.verify(root)
        directory = root / "actions"
        if directory.is_symlink():
            raise c.Reject("Invalid supplemental directory")
        c.ensure_directory(directory)
        if not any(directory.iterdir()):
            if audit.trading_dates(today) and clock >= audit.window(today)[0]:
                raise c.Reject("Prepare before collection or on a later day")
            c.write(directory / "start.txt", f"{today}\n".encode())
        return _history(root, quota)[0]


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--collect", action="store_true")
    args = p.parse_args()
    if args.plan:
        print(json.dumps(dict(primary=universe.describe(), rotation=ROTATION, endpoints=KINDS,
                              nominal_total=len(universe.PLAN) + len(KINDS))))
    elif args.prepare:
        print(json.dumps(prepare(Path(os.environ["STATE_DIRECTORY"])), sort_keys=True))
    elif args.verify:
        print(json.dumps(verify(args.verify), sort_keys=True))
    else:
        print(run(Path(os.environ["STATE_DIRECTORY"])))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, c.Reject, KeyError, TypeError):
        sys.exit("Supplemental action collection or replay failed. Inspect private archive.")
