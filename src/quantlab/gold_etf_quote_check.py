"""Cross-check two held ETF events against the frozen Jackson Crow price release."""
import csv
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from quantlab.gold_etf_events import DIGEST, REFERENCES, inspect
from quantlab.gold_quarter_lab import PARENT

# Date pairs, splits after the quote through 2020-04-01, and uncompressed file hashes.
SOURCES = {
    "TNA": (23656, "2013-12-11", "2013-12-12", ("2017-05-01",),
            "ff7f0a93608202dbc03987d38469a3c844517e9daa8ffca0b700c7353056640d"),
    "RXL": (20878, "2011-09-20", "2011-09-21", ("2013-06-10","2015-05-20"),
            "06e78aa1fe224b31c310b882d902149883ae4492d47d3d9ceff2024c07dc2181"),
}


def read_checked(file, digest):
    raw = file.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected release for {file.name}")
    return raw.decode("ascii")


def quote(value, factor):
    # Reject off-tick quotes beyond floating point noise. Do not round the archive.
    if type(factor) is not int or factor not in (2,4):
        raise ValueError("Unexpected split factor")
    native = Decimal(value)*factor
    if not native.is_finite() or native <= 0:
        raise ValueError("Invalid quote")
    tick = native.quantize(Decimal(".01"))
    if tick <= 0 or abs(native-tick) > Decimal(".00001"):
        raise ValueError("Unresolved quote precision")
    return tick


def verify(folder, source):
    from quantlab.gold_etf_replay import NATIVE, verify_native
    events = json.loads(read_checked(folder/"etf-events.json", DIGEST))
    if events["snapshot"] != PARENT:
        raise ValueError("Wrong snapshot")
    report = {}
    for code,(key,prior,day,splits,digest) in SOURCES.items():
        row, = [r for r in events["rows"] if r[0]==key and r[-1]==day]
        event = inspect(row,code,day)
        if not event["fits"] or event["check"]!="Agrees at stated precision":
            raise ValueError("Unresolved distribution")
        prices = list(csv.DictReader(StringIO(read_checked(source/(code+".csv"),digest))))
        days = [p["Date"] for p in prices]
        i = days.index(day)
        if (not i or days[i-1]!=prior or days[-1]!="2020-04-01"
                or days != sorted(set(days)) or tuple(sorted(set(splits))) != splits
                or not all(day<s and s in days for s in splits)
                or any(int(p["Volume"]) <= 0 for p in prices[i-1:i+1])):
            raise ValueError("Unexpected quote dates")
        factor = 2**len(splits)
        before,after = [quote(p["Close"],factor) for p in prices[i-1:i+1]]
        if NATIVE[code] != (prior,str(before),str(after)):
            raise ValueError("Pinned closing prices changed")
        verify_native(code,prior,*row[2:4])
        old,new = [Decimal(str(v)) for v in row[2:4]]
        cash = Decimal(REFERENCES[code,day][0])
        change = (after+cash)/before - (new+cash)/old
        report[code] = dict(day=day, prior=prior, splits=splits, factor=factor,
            source_sha256=digest, closes=[str(before),str(after)],
            archive_match=(before,after)==(old,new), difference_bp=float(change*10000),
            vendor_volumes=[row[6],int(prices[i]["Volume"])], volume_basis_verified=False,
            holding_return=float((after+cash-before)/before), execution_authorized=False)
    return report


def impact(data, report):
    """Reprice every affected window, including windows needing both events."""
    from quantlab.gold_etf_replay import corrections
    from quantlab.gold_incremental import QualificationIndex
    from quantlab.gold_mark_replay import account

    marks = corrections(data)["marks"]
    index = QualificationIndex(data)
    cells = {(m["key"],m["day"]):m for m in marks.values()}
    index.update(index.release, cells)
    groups = {}
    for rule,start,end in sorted(index.ready):
        fixes = [cells[c] for c in sorted(index.missing[rule,start,end])]
        symbols = sorted({m["code"] for m in fixes} - {"SPY"})
        if not symbols:
            continue
        alternative = [dict(m,value=report[m["code"]]["holding_return"])
                       if m["code"] in report else m for m in fixes]
        qs = data["quarters"][start:end+1]
        original = account(qs,rule,fixes)
        changed = account(qs,rule,alternative)
        control = account(qs,rule,alternative,data["funds"]["SPY"])
        if changed["uses"]+control["uses"] != len(fixes):
            raise ValueError("Unexpected event use")
        name = "+".join(symbols)
        group = groups.setdefault(name,dict(windows=0,max_abs_per_10000=0.))
        if original["uses"] != changed["uses"]:
            raise ValueError("Holding correction count changed")
        group["windows"] += 1
        diff = abs(changed["nav"]-original["nav"])*10000
        group["max_abs_per_10000"] = max(group["max_abs_per_10000"],diff)
    return groups


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("source",type=Path)
    parser.add_argument("--package",type=Path,help="Also measure holding-only sensitivity")
    args = parser.parse_args()
    report = verify(args.folder,args.source)
    if args.package:
        from quantlab.gold_action_queue import isolated
        from quantlab.gold_continuous_lab import assemble
        from quantlab.gold_window_gaps import window_gaps
        data = assemble(args.package,args.folder,etf=True)
        data["windows"] = window_gaps(data)
        days = json.loads((args.package/"execution.json").read_bytes())["markets"]["US"]["days"]
        data["review"] = isolated(args.folder,data,days)
        report["sensitivities"] = impact(data,report)
    print(json.dumps(report,indent=2))
