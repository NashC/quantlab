"""Review disputed ex-date closes in the Treasury study. Never change or approve data."""

import argparse
import json
import sys
from datetime import date
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.close_uncertainty import _bp, _pair, _signed_bp
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import _replay
from quantlab.history_sources import _read
from quantlab.ief_evidence import _PUBLIC, _SOURCE, _matches, _public
from quantlab.price_evidence import _OTHER, _observations, _price
from quantlab.research_policy import _closes
from quantlab.study_registration import FIRST, LAST, SYMBOLS
from quantlab.treasury_actions import investigate as treasury_actions

# Manual secondary observations, reviewed December 13, 2026. See DIVIDEND_CLOSES.md.
_DIGRIN = {
    ("IEF", "2007-09-04"): "83.65",
    ("IEF", "2007-11-01"): "84.86",
    ("SPY", "2010-06-18"): "111.73",
    ("SPY", "2011-09-16"): "121.52",
    ("SPY", "2015-12-18"): "200.02",
}
_UBS = "https://www.sec.gov/Archives/edgar/data/1114446/000111444615005852/tc2960467i_0fwp.htm"


def _sources(public, additional):
    quotes = {}
    for (symbol, day), close in _DIGRIN.items():
        source = f"https://www.digrin.com/stocks/detail/{symbol}/"
        quotes[symbol, day] = [dict(close=close, basis="secondary", source=source, document_sha256=None)]
    quotes["SPY", "2015-12-18"].append(
        dict(close="200.02", basis="secondary", source=_UBS, document_sha256=None))
    for day, row in public.items():
        quotes.setdefault(("IEF", day), []).append(
            dict(close=row["close"], basis="secondary", source=_SOURCE, document_sha256=_PUBLIC))
    for key, observation in additional:
        group = quotes.setdefault(key, [])
        for prior in group:
            if prior["basis"] == observation["basis"] and (
                    prior["source"] == observation["source"] or
                    (prior["document_sha256"] and prior["document_sha256"] == observation["document_sha256"])):
                raise ValueError("Repeated quote source for one symbol, date and basis")
        group.append(observation)
    return quotes


def _returns(prior, bar, cash):
    start, close = _price(prior["close"]), _price(bar["close"])
    if start <= cash:
        raise ValueError("Nonpositive discounted prior close")
    adjusted = _price(bar["adjusted_close"]) / _price(prior["adjusted_close"])
    return dict(close=bar["close"], prior_close=prior["close"],
                reinvested_bp=_signed_bp((close + cash) / start - 1),
                adjusted_minus_backward_bp=_signed_bp(adjusted - close / (start - cash)),
                adjusted_minus_price_only_bp=_signed_bp(adjusted - close / start))


def _event(symbol, previous, day, eodhd, marilux, amount, staged, observations):
    cash = _price(amount)
    a, b = _price(eodhd[day]["close"]), _price(marilux[day]["close"])
    evidence = [dict(row, matches=_matches(_price(row["close"]), a, b)) for row in observations]
    def shared(group):
        return [s for s in ("eodhd", "marilux") if all(s in q["matches"] for q in group)]

    common = shared(evidence) if evidence else None
    bases = sorted({q["basis"] for q in evidence})
    by_basis = {basis: shared([q for q in evidence if q["basis"] == basis]) for basis in bases}
    # A displayed cent must be unique. Do not resolve half-cent ties by rounding.
    cent = Fraction(round(a * 100), 100)
    same_cent = max(abs(a - cent), abs(b - cent)) < Fraction(1, 200)
    if not evidence:
        disposition = "NO_OBSERVATION"
    elif not common:
        disposition = "NO_COMMON_MATCH"
    elif len(common) == 2:
        disposition = "CENT_AGREEMENT" if same_cent else "AMBIGUOUS"
    else:
        disposition = common[0].upper() + "_ONLY_MATCH"
    low, high = sorted((a, b))
    ratio = (1 + cash / low) / (1 + cash / high)
    reported = Fraction(staged) if staged is not None else None
    if reported is not None and reported <= 0:
        raise ValueError("Nonpositive staged cash")
    prior = _price(marilux[previous]["close"])
    return dict(symbol=symbol, date=day, previous=previous, issuer_cash=amount, staged_cash=staged,
                staged_cash_status=("MISSING" if reported is None else "MATCH" if reported == cash else "DIFFERENT"),
                staged_minus_issuer_daily_bp=None if reported is None else _signed_bp((reported - cash) / prior),
                prior_closes_agree=_price(eodhd[previous]["close"]) == prior,
                eodhd=_returns(eodhd[previous], eodhd[day], cash),
                marilux=_returns(marilux[previous], marilux[day], cash),
                reinvestment_spread_bp=_bp(ratio - 1), same_display_cent=same_cent,
                observations=evidence, matches_by_basis=by_basis, common_matches=common, disposition=disposition)


def _review(symbol, days, panel, paired, ledger, staged, quotes):
    bars = [row for row in panel["bars"] if days[0] <= row["date"] <= days[-1]]
    left, right = _closes(bars), _closes(paired)
    if list(left) != days or list(right) != days:
        raise ValueError(f"Incomplete study prices for {symbol}")
    if left[days[0]] != right[days[0]] or left[days[-1]] != right[days[-1]]:
        raise ValueError(f"Check separate entry or terminal exposure for {symbol}")
    cash = {day for day in ledger.rows if days[0] < day <= days[-1]}
    reported = {r["date"] for r in panel["dividends"] if days[0] < r["date"] <= days[-1]}
    if (not cash or not any(days[0] < d <= days[-1] for d in staged)
            or ledger.first > days[1] or ledger.through < days[-1]
            or cash != reported or not cash <= left.keys()
            or any(days[0] < d <= days[-1] and d not in cash for d in staged)):
        raise ValueError(f"Review dividend coverage for {symbol}")
    eodhd = {row["date"]: row for row in bars}
    marilux = {row["date"]: row for row in paired}
    splits = {r["date"] for r in panel["splits"]}
    if splits & cash or (symbol == "IEF" and splits):
        raise ValueError(f"Review split basis for {symbol}")
    return [_event(symbol, prior, d, eodhd, marilux, ledger.rows[d], staged.get(d), quotes.get((symbol, d), []))
            for prior, d in pairwise(days) if d in cash and left[d] != right[d]]


def investigate(home, reference, paired_inventory, inventory, events, public_ief, additional=None):
    public = _public(_read(public_ief))
    extra = _read(additional) if additional is not None else None
    supplemental = list(_observations(extra, _OTHER)) if extra is not None else []
    quotes = _sources(public, supplemental)
    # Reuse the full action review for the same original three-endpoint pilot.
    # Calculate with exact issuer terms even though the review displays rounded bounds.
    actions = treasury_actions(home, reference, events)
    manifest = json.loads(_blob(home / "history" / "snapshots", reference))
    panels = json.loads(_blob(home / "history" / "objects", manifest["normalized_sha256"]))
    start, end = date.fromisoformat(FIRST), date.fromisoformat(LAST)
    _, days = _window(SYMBOLS, start, end, manifest["through"])
    paired = _pair(home, paired_inventory, manifest, days)
    _, _, staged, _ = _replay(home, inventory, manifest)
    kind, key, ledgers = _read_evidence(events, manifest)
    if (kind != "issuer" or actions["issuer_sha256"] != key
            or (actions["start"], actions["through"]) != (start, end)):
        raise ValueError("Issuer evidence or study window changed during action review")
    rows = []
    for symbol in SYMBOLS:
        fund = _review(symbol, days, panels[symbol], paired[symbol], ledgers[symbol]["dividends"],
                       staged.get(symbol), quotes)
        for row in fund:
            row["eodhd_implied_cash"] = actions["funds"][symbol]["events"][row["date"]]
        rows.extend(fund)
    reviewed = {(r["symbol"], r["date"]) for r in rows}
    if any(k not in reviewed for k, _ in supplemental):
        raise ValueError("Additional evidence outside the disputed ex-dates")
    return dict(schema=2, status="REVIEW", research_authorized=False, corrections_applied=False,
                independence="unverified", venue_verified=False, paired_inventory_status="UNQUALIFIED",
                capture_issues=actions["capture_issues"], split_basis=actions["split_basis"],
                inputs=dict(eodhd_snapshot=reference, paired_inventory=paired_inventory, inventory=inventory,
                            action_review_sha256=digest(json_bytes(actions)),
                            transcription_sha256=digest(json_bytes(
                                [dict(symbol=s, date=d, observations=obs)
                                 for (s, d), obs in sorted(_sources({}, []).items())])),
                            issuer=key, public_ief=_PUBLIC, additional=digest(extra) if extra is not None else None),
                start=FIRST, through=LAST, sessions_per_fund=len(days), symbols=SYMBOLS, events=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".quantlab")
    parser.add_argument("--reference", required=True, help="EODHD snapshot")
    parser.add_argument("--inventory", required=True, help="Marilux dividend inventory")
    parser.add_argument("--paired-inventory", required=True, help="Marilux price ZIP pair")
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--public-ief", type=Path, required=True, help="Pinned etfs/IEF.csv")
    parser.add_argument("--additional", type=Path, help="Optional P9 supplemental quotes for disputed ex-dates")
    sys.stdout.buffer.write(json_bytes(investigate(**vars(parser.parse_args()))))
    sys.exit(2)  # A completed review still leaves the original research gates in force.
