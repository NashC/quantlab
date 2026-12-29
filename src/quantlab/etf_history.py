"""US ETF signal-date screens on the existing retrospective EODHD universe."""
from quantlab import volume_basis
import argparse
from base64 import b64encode
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import date
import gzip
import json
from pathlib import Path
import re

import duckdb
import numpy as np
import pandas as pd

from quantlab.calendar import xnys


def blocked_codes(edges, signal, fill):
    """A published notice may affect next-session eligibility only from its publication."""
    blocked = set()
    for old, new, publication, effective, _ in edges:
        if publication and publication <= signal and effective:
            code = old if effective <= fill else new
            if code:
                blocked.add(code)
    return blocked


@dataclass(frozen=True)
class Rules:
    price: float = 5
    adv: float = 1_000_000
    history: int = 253
    clean: int = 252
    quarantine: bool = False
    leveraged: bool = False
    unknown: bool = True
    dedupe: bool = True
    venue: str = ""
    asset: str = ""
    region: str = ""


def categories(name):
    """Only explicit name cues. Unknown is preferable to guessing a domicile."""
    text = (name or "").lower()
    def first(groups):
        return next((k for k, expr in groups if re.search(r"\b("+expr+r")\b", text)), "Unknown")
    asset = first([("Multi-asset", "allocation|multi.asset|balanced"),
                   ("Real estate", "reit|reits|real estate"),
                   ("Fixed income", "bonds?|treasury|municipal|fixed income|high yield|t.bills?"),
                   ("Equity", "equity|stocks?|s&p 500|nasdaq.100|russell 2000|dividend|large cap|small cap"),
                   ("Commodity", "commodity|commodities|gold trust|silver trust|crude oil"),
                   ("Crypto", "bitcoin|ethereum")])
    region = first([("Global", "global|all world|acwi"),
                    ("Emerging", "emerging|frontier"),
                    ("International", "international|ex.us|ex.u.s|eafe"),
                    ("Asia Pacific", "asia|china|japan|india|korea|taiwan|australia"),
                    ("Europe", "europe|european|germany|eurozone|united kingdom"),
                    ("US", r"us|u\.s|usa|united states|s&p 500|russell 2000")])
    return asset, region


def mandate(name):
    s = (name or "").lower()
    if re.search(r"\b(inverse|bear|ultra(short|pro short)|short (qqq|s&p|dow|russell))\b|\bproshares short\b|[-−]\d+(\.\d+)?x\b", s):
        return "inverse"
    if re.search(r"\b(ultrapro|leverage[d]?|bull|[2-9]x|1\.\d+x)\b|proshares ultra\b", s):
        return "leveraged"
    return "regular" if re.search(r"\b(etf|fund|trust)\b", s) else "unknown"


def qualify(rows, funds, rules=Rules()):
    reasons, peers = [], {}
    for i, (j, price, adv, history, clean, _, peer, blocked) in enumerate(rows):
        code, _, venue, currency, identity, label, asset, region = funds[j]
        reason = ""
        if blocked:
            reason = blocked
        elif currency != "USD":
            reason = "currency"
        elif ((rules.venue and rules.venue != venue) or (rules.asset and rules.asset != asset)
              or (rules.region and rules.region != region)):
            reason = "scope"
        elif identity == "quarantine" and not rules.quarantine:
            reason = "identity"
        elif label in ("leveraged", "inverse") and not rules.leveraged:
            reason = "mandate"
        elif label == "unknown" and not rules.unknown:
            reason = "unknown"
        elif price is None or price < rules.price:
            reason = "price"
        elif adv is None or adv < rules.adv:
            reason = "liquidity"
        elif history < rules.history:
            reason = "history"
        elif clean < rules.clean:
            reason = "returns"
        elif peer and rules.dedupe:
            peers.setdefault(peer, []).append((-adv, code, i))
        reasons.append(reason)
    for group in peers.values():
        for _, _, i in sorted(group)[1:]:
            reasons[i] = "duplicate"
    return reasons


def streak(mask):
    n = np.arange(1, len(mask)+1)
    return n - np.maximum.accumulate(np.where(mask, 0, n))


def features(ix, prices, volume, valid, economic, matched, signals):
    """Sparse quotes to consecutive session windows. No forward filling."""
    if np.any(np.diff(ix) <= 0):
        raise ValueError("Duplicate or unsorted session")
    size = ix[-1] - ix[0] + 1
    offsets = ix - ix[0]
    p = np.zeros(size)
    d = np.zeros(size)
    r = np.zeros(size)
    ok = valid & np.isfinite(prices) & (prices > 0) & np.isfinite(volume) & (volume > 0)
    p[offsets[ok]] = prices[ok]
    d[offsets[ok]] = prices[ok] * volume[ok]
    hist = streak(p > 0)
    good = matched & (hist[offsets] >= 2) & np.isfinite(economic) & (economic > -1)
    r[offsets[good]] = np.log1p(economic[good])
    mask = np.zeros(size, bool)
    mask[offsets[good]] = True
    clean = streak(mask)
    for k in range(int(np.searchsorted(signals, ix[0])), len(signals)):
        i = signals[k] - ix[0]
        if i >= size or not hist[i]:
            yield k, [None, None, 0, 0, None], None
            continue
        adv = float(d[i-62:i+1].mean()) if hist[i] >= 63 else None
        ret = float(np.expm1(r[i-251:i+1].sum())) if clean[i] >= 252 else None
        trail = p[i-62:i+1].tobytes() if adv is not None else None
        yield k, [float(p[i]), adv, int(hist[i]), int(clean[i]), ret], trail


def schedule(as_of):
    start, end = date(1969, 12, 1), date(2026, 1, 9)
    days = [x.date().isoformat() for x in xnys(start, end).sessions_in_range(start, end)]
    if as_of:
        if as_of not in days or not "2010-12-31" <= as_of <= "2025-12-31":
            raise ValueError("Expected an XNYS close from 2010-12-31 through 2025-12-31")
        return days, np.array([days.index(as_of)])
    return days, np.array([i-1 for i, day in enumerate(days)
                           if "2011" <= day[:4] <= "2025" and day[:7] != days[i-1][:7]])


def load(base, as_of=None):
    days, signals = schedule(as_of)
    dates = [days[i] for i in signals]
    fills = [days[i+1] for i in signals]
    rows = [[] for _ in signals]
    peers = [{} for _ in signals]
    with duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as db:
        for table in ("prices", "universe"):
            db.read_parquet(str(base/"inputs-v4"/(table+".parquet"))).create_view(table)
        db.read_parquet(str(base/"master-v1/listings.parquet")).create_view("listings")
        directory = db.execute("""SELECT u.id,u.code,coalesce(l.name,''),u.venue,u.currency,u.identity_status
            FROM universe u LEFT JOIN listings l USING(listing_id)
            WHERE u.market='US' AND u.asset_class='ETF' ORDER BY u.code""").fetchall()
        funds = [[*f[1:], mandate(f[2]), *categories(f[2])] for f in directory]
        ids = {f[0]: j for j, f in enumerate(directory)}
        if len(ids) != len(funds) or len(set(f[0] for f in funds)) != len(funds):
            raise ValueError("Ambiguous feed join")
        edges = db.read_parquet(str(base/"calendar-v1/edges.parquet")).project(
            "old_code,new_code,publication::VARCHAR,effective::VARCHAR,source").fetchall()
        holds = [blocked_codes(edges, s, f) for s, f in zip(dates, fills)]
        db.register("sessions", pd.DataFrame({"day": days[:signals[-1]+1],
                                              "ix": np.arange(signals[-1]+1)}))
        # Keep memory bounded, including on the Pi. Each feed belongs to one batch.
        volume_basis.register(db)
        db.execute("""CREATE TEMP VIEW history AS
            SELECT prices.id,ix,close_price,volume/divisor AS volume,valid AND NOT recovered AS usable,economic,
            status IN (9,10,11) AND NOT recovered AS matched
            FROM prices JOIN sessions ON session=day::DATE
            LEFT JOIN split_intervals z ON z.id=prices.id AND session>=z.since::date AND session<z.until_day::date""")
        for start in range(0, len(funds), 512):
            batch = [f[0] for f in directory[start:start+512]]
            x = db.execute("SELECT * FROM history WHERE id IN (SELECT unnest(?)) ORDER BY id,ix",
                           [batch]).fetchnumpy()
            cuts = np.r_[0, np.flatnonzero(np.diff(x["id"]))+1, len(x["id"])]
            values = [np.ma.filled(x[name], fill) for name, fill in
                      (("ix", 0), ("close_price", np.nan), ("volume", np.nan),
                       ("usable", False), ("economic", np.nan), ("matched", False))]
            for a, b in zip(cuts, cuts[1:]):
                if a == b:
                    continue
                j = ids[x["id"][a]]
                code = funds[j][0]
                for k, fields, trail in features(*(v[a:b] for v in values), signals):
                    row = [j, *fields, "", "dated transition" if code in holds[k] else ""]
                    rows[k].append(row)
                    if trail:
                        group = peers[k]
                        previous = group.setdefault(trail, row)
                        if previous is not row and len(np.unique(np.frombuffer(trail))) >= 20:
                            previous[6] = row[6] = funds[previous[0]][0]
    for panel in rows:
        panel.sort(key=lambda r: r[0])
    return dict(dates=dates, fills=fills, funds=funds, rows=rows)


def write(data, root):
    from quantlab.universe_view import render
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    payload = b64encode(gzip.compress(raw, compresslevel=4, mtime=0)).decode()
    (root/"universe.html").write_text(render().replace("__PAYLOAD__", payload))
    funds = data["funds"]
    summary = []
    with (root/"eligible.csv").open("w", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["signal","next_session","code","price","adv63","history","clean","return252"])
        for s, f, panel in zip(data["dates"], data["fills"], data["rows"]):
            reasons = qualify(panel, funds)
            counts = Counter(reasons)
            broad = qualify(panel, funds, Rules(quarantine=True, leveraged=True))
            summary.append(dict(signal=s, next_session=f, ever_seen=len(panel),
                                traded=sum(r[1] is not None for r in panel),
                                eligible=counts.pop("", 0), without_identity_or_mandate=broad.count(""),
                                **counts))
            for row, reason in zip(panel, reasons):
                if not reason:
                    out.writerow([s, f, funds[row[0]][0], *row[1:6]])
    result = pd.DataFrame(summary).fillna(0)
    result.to_csv(root/"monthly.csv", index=False, float_format="%.0f")
    print(result.iloc[[0, -1]].to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--as-of", help="Single XNYS close YYYY-MM-DD")
    args = parser.parse_args()
    data = load(args.base, args.as_of)
    args.output.mkdir(mode=0o700)
    write(data, args.output)
