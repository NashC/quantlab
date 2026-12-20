"""Independent checks on P45 ticket reconstruction and midpoint costs."""
import csv
from collections import defaultdict
from datetime import datetime
from decimal import Context, Decimal as D, localcontext
from io import StringIO
from zoneinfo import ZoneInfo

from quantlab.historian import require
from quantlab.strategy_audit import _same


def holdings(name, rows, targets):
    expected = {(t["session"], t["symbol"]): t["orders"][name] for t in targets}
    with localcontext(Context(prec=100)):
        for row in rows:
            if row["date"] < "2011-01-01":
                continue
            for ticker, sleeve in row["sleeves"].items():
                delta = D(sleeve["after_usd"]) - D(sleeve["marked_usd"])
                value = expected.pop((row["date"], ticker), None)
                if value is None:
                    require(abs(delta) < D("1e-30"), "Missing P45 order")
                else:
                    _same(value, delta, "signed order")
    require(not expected, "Extra P45 order")


def verify(targets, coverage, raw=None, *, check_source=True):
    events = defaultdict(list)
    if raw is not None:
        for row in csv.DictReader(StringIO(raw.decode("utf8"))):
            stamp = datetime.fromisoformat(row["quote_utc"])
            events[row["symbol"], stamp.date().isoformat()].append((stamp, D(row["bid"]), D(row["ask"])))
    totals = defaultdict(list)
    seen = set()
    with localcontext(Context(prec=100)):
        for t in targets:
            key = t["symbol"], t["session"]
            close = datetime.fromisoformat(t["close_utc"])
            local = close.astimezone(ZoneInfo("America/New_York"))
            require(key not in seen and local.date().isoformat() == key[1]
                    and local.strftime("%H:%M:%S") in ("13:00:00", "16:00:00"), "Invalid P45 close")
            seen.add(key)
            stamp = datetime.fromisoformat(t["quote_utc"]) if t["quote_utc"] else None
            if stamp is not None:
                require(0 < (close-stamp).total_seconds() <= 60, "Invalid P45 match")
            bp = D(0)
            if check_source:
                prices = sorted(e for e in events[key] if 0 < (close-e[0]).total_seconds() <= 60)
                require(stamp == (prices[-1][0] if prices else None), "Wrong P45 quote")
                if prices:
                    _, bid, ask = prices[-1]
                    bp = (ask / ((ask+bid)/2) - 1) * 10000
            for name, value in t["orders"].items():
                totals[name].append((abs(D(value)), stamp is not None, bp))
        require(totals.keys() == coverage.keys(), "Incomplete P45 portfolios")
        for name, orders in totals.items():
            stats = coverage[name]
            matched = [(v,bp) for v,m,bp in orders if m]
            covered = sum((v for v,_ in matched), D(0))
            require(stats["tickets"] == len(orders) and stats["matched"] == len(matched)
                    and (stats["half_spread_bp"] is None) == (not matched), "Wrong P45 counts")
            _same(stats["gross"], sum(v for v,_,_ in orders), "gross volume")
            _same(stats["covered"], covered, "covered volume")
            if matched:
                require(0 <= D(stats["half_spread_bp"]) < 10000, "Invalid P45 spread")
                if check_source:
                    _same(stats["half_spread_bp"], sum(v*bp for v,bp in matched)/covered, "half spread")
