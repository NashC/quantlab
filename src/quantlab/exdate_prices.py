"""Reconcile disputed ex-date prices against published cents, without selecting a feed."""

import argparse
import os
from datetime import date
from fractions import Fraction
from pathlib import Path

from quantlab.action_accounting import _number
from quantlab.close_uncertainty import _pair
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _load, _window
from quantlab.history_events import _KNOWN_SPLITS, _read_evidence
from quantlab.history_inventory import check_staged_sources
from quantlab.history_sources import _json, _read
from quantlab.ief_evidence import _PUBLIC, _SOURCE, _matches, _public
from quantlab.portfolio import Rebalance, _period
from quantlab.price_evidence import _price
from quantlab.research_policy import _closes
from quantlab.study_registration import FIRST, LAST, SYMBOLS

# Transcribed close column only. See P14_PRICES.md for dates and source limitations.
_DIGRIN = {"IEF": {"2007-09-04": "83.65", "2007-11-01": "84.86"},
           "SPY": {"2010-06-18": "111.73", "2011-09-16": "121.52", "2015-12-18": "200.02"}}
_UBS = "https://www.sec.gov/Archives/edgar/data/1114446/000111444615005852/tc2960467i_0fwp.htm"
_UBS_QUOTES = {"2015-12-18": "200.02"}


def manual_quotes():
    """One transcription shared by the signed and unsigned ex-date diagnostics."""
    for symbol, quotes in _DIGRIN.items():
        for day, close in quotes.items():
            yield symbol, day, f"https://www.digrin.com/stocks/detail/{symbol}/", close
    for day, close in _UBS_QUOTES.items():
        yield "SPY", day, _UBS, close


def _observations(symbol, day, public):
    quotes = [(url, price) for s, d, url, price in manual_quotes() if (s, d) == (symbol, day)]
    if symbol == "IEF" and day in public:
        quotes.append((_SOURCE, public[day]["close"]))
    return quotes


def _fund(symbol, days, left, right, cash, public):
    a, b = _closes(left), _closes(right)
    if list(a) != days or list(b) != days or not cash.keys() <= set(days[1:]):
        raise ValueError("Require matching sessions and in-window ex-dates")
    for amount in cash.values():
        _price(amount)
    gaps = [d for d in days if a[d] != b[d]]
    events = []
    for day in gaps:
        if day not in cash:
            continue
        x, y, amount = a[day], b[day], _price(cash[day])
        # A cent publication is compatible with every value within half a cent,
        # including ties. Even a unique match does not establish source lineage.
        quotes = [dict(source=url, close=quote, compatible=_matches(_price(quote), x, y))
                  for url, quote in _observations(symbol, day, public)]
        events.append(dict(date=day, eodhd=_number(x), marilux=_number(y), issuer_cash=cash[day],
                           observations=quotes,
                           raw_marilux_over_eodhd_bp=_number((y / x - 1) * 10000),
                           units_eodhd_over_marilux_bp=_number(((1 + amount / x) / (1 + amount / y) - 1) * 10000)))
    result = dict(different_closes=len(gaps), disputed_endpoints=[d for d in (days[0], days[-1]) if d in gaps],
                  ex_date_disputes=events)
    # Reset dates are the first observed session of a new period. Both
    # calendars were required to match the full XNYS window above.
    result["reset_disputes"] = {}
    dates = [date.fromisoformat(d) for d in days]
    for frequency in Rebalance:
        periods = [_period(d, frequency) for d in dates]
        resets = [days[i] for i in range(1, len(days)) if periods[i] != periods[i - 1]]
        disputed = [d for d in resets if a[d] != b[d]]
        disputed.sort(key=lambda d: abs(b[d] / a[d] - 1), reverse=True)
        result["reset_disputes"][frequency.value] = [
            dict(date=d, ex_date=d in cash, eodhd=_number(a[d]), marilux=_number(b[d]),
                 raw_marilux_over_eodhd_bp=_number((b[d] / a[d] - 1) * 10000)) for d in disputed]
    if symbol == "IEF":
        transfer = "2007-08-31"
        if transfer not in days[:-1]:
            raise ValueError("IEF comparison requires the listing transfer and next session")
        result.update(transfer_session=transfer, next_session=days[days.index(transfer) + 1],
                      disagreements_through_transfer=sum(d <= transfer for d in gaps),
                      first_disagreement=gaps[0] if gaps else None,
                      disagreements_through_2008=sum(d < "2009-01-01" for d in gaps))
    return result


def _check_splits(symbol, panel, cover):
    # The pinned IEF series is split-adjusted. A later split could restate
    # earlier levels. Accept only the exact pilot interval and split terms.
    rows = panel["splits"]
    ratios = {r["date"]: Fraction(r["ratio"]) for r in rows}
    if (not cover or cover["first"] != FIRST or cover["through"] != LAST
            or panel["actions"] != "EODHD reported" or len(rows) != len(ratios)
            or ratios != _KNOWN_SPLITS.get(symbol, {})):
        raise ValueError(f"Review {symbol} split basis before comparing quotes")


def investigate(home, eodhd_snapshot, inventory, issuer, public):
    public_rows = _public(_read(public))
    source, panels, _ = _load(home, eodhd_snapshot, include_splits=True)
    if source["provider"] != "EODHD" or set(panels) != set(SYMBOLS):
        raise ValueError("Expected the three-fund EODHD pilot")
    manifest = _json(_blob(home / "history" / "snapshots", eodhd_snapshot))
    _, days = _window(SYMBOLS, date.fromisoformat(FIRST), date.fromisoformat(LAST), source["through"])
    staged = _pair(home, inventory, manifest, days)
    kind, key, ledgers = _read_evidence(issuer, manifest)
    if kind != "issuer":
        raise ValueError("Require issuer evidence")
    check_staged_sources(home, ledgers, inventory)
    funds = {}
    for symbol in SYMBOLS:
        ledger = ledgers.get(symbol, {}).get("dividends")
        if not ledger or ledger.first > days[1] or ledger.through < LAST or ledger.provisional(days[1], LAST):
            raise ValueError(f"Review missing or provisional {symbol} cash")
        panel = panels[symbol]
        cover = source["prices"][symbol]["split_coverage"]
        _check_splits(symbol, panel, cover)
        cash = {d: v for d, v in ledger.rows.items() if FIRST < d <= LAST}
        if cash.keys() != {r["date"] for r in panel["dividends"]}:
            raise ValueError(f"Reconcile missing {symbol} ex-dates")
        funds[symbol] = _fund(symbol, days, panel["bars"], staged[symbol], cash, public_rows)
    return dict(schema=1, status="REVIEW", research_authorized=False, independence="unverified",
                split_basis="conditional_on_provider", sessions=len(days), funds=funds,
                eodhd_snapshot=eodhd_snapshot, inventory=inventory, issuer_sha256=key, public_ief_sha256=_PUBLIC,
                capture_issues=source["issues"], transcription_sha256=digest(json_bytes(dict(digrin=_DIGRIN, ubs=_UBS_QUOTES))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--eodhd-snapshot", required=True)
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    parser.add_argument("--public", type=Path, required=True, help="Pinned etfs/IEF.csv from P12")
    print(json_bytes(investigate(**vars(parser.parse_args()))).decode(), end="")
    raise SystemExit(2)
