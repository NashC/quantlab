"""Offline IEF cash correction scenario. Never modify or approve a history or score a study."""

import argparse
import json
import sys
from datetime import date
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from quantlab.close_uncertainty import _adjustments, _pair, _signed_bp
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import _replay
from quantlab.research_actions import decimal_text, growth
from quantlab.research_grades import hold_bounds
from quantlab.research_policy import _closes
from quantlab.study_registration import FIRST, LAST, SYMBOLS, protocol
from quantlab.treasury_actions import investigate as treasury_actions

_EX = "2007-09-04"
_CASH = "0.333602"


def _proposal(inputs, issuer, staged, implied, adjustments):
    """Fail closed on a changed issuer row, revised delivery or ambiguous adjustment."""
    if (issuer.get(_EX) != Fraction(_CASH) or issuer.keys() - staged.keys() != {_EX}
            or staged.keys() - issuer.keys()):
        raise ValueError("Expected exactly the reviewed IEF omission and issuer amount")
    if (implied["status"] != "BOUNDED" or implied["compatible"]["issuer"] is not True
            or implied["zero_cash_compatible"] is not False or implied["new_per_old"] != "1"):
        raise ValueError("The EODHD adjustment no longer corroborates issuer cash")
    exceptions = adjustments["backward_exceptions_above_one_bp"]
    if (len(exceptions) != 1 or exceptions[0]["date"] != _EX
            or Fraction(exceptions[0]["no_cash_gap_bp"]) > 1):
        raise ValueError("Review changed Marilux adjustment evidence")
    # Bind the proposed insert to the exact in-window ledger. Keep other staged
    # amounts intact, even where their precision differs from the issuer's.
    overlay = {d: decimal_text(v) for d, v in staged.items()}
    overlay[_EX] = _CASH
    return dict(version=1, symbol="IEF", ex_date=_EX, basis="ex_date_usd_per_new_share",
                operation="insert_missing_cash", before=None, proposed_cash=_CASH,
                overlay_ledger_sha256=digest(json_bytes(overlay)),
                remaining_amount_differences=sorted(d for d in staged if staged[d] != issuer[d]),
                target="staged_dividend_inventory", status="PROPOSED_ONLY", inputs=inputs,
                price_override=None, adjustment_exception=exceptions[0], implied_cash=implied)


def _levels(prices, cash, splits):
    """Check every exact compounded return independently against reinvested holdings."""
    days = list(prices)
    if (len(days) < 2 or days != sorted(days) or (cash.keys() | splits.keys()) - set(days[1:])
            or any(v <= 0 for source in (prices, cash, splits) for v in source.values())):
        raise ValueError("Expected positive prices and actions on aligned sessions")
    prior = prices[days[0]]
    units = Fraction(1) / prior
    level = Fraction(1)
    marks = [Decimal(1)]
    for day in days[1:]:
        close, amount, ratio = prices[day], cash.get(day, 0), splits.get(day, 1)
        level *= growth(prior, close, amount, ratio)
        units *= ratio
        units += units * amount / close
        if level != units * close:
            raise ValueError("Reinvestment and return chains disagree")
        marks.append(Decimal(level.numerator) / level.denominator)
        prior = close
    return marks


def _mix(levels, weights):
    parts = [(Decimal(w), levels[s]) for s, w in weights.items()]
    if not parts or any(w <= 0 for w, _ in parts) or sum(w for w, _ in parts) != 1:
        raise ValueError("Expected fully invested long-only weights")
    return [sum(w * level for (w, _), level in zip(parts, row, strict=True))
            for row in zip(*(marks for _, marks in parts), strict=True)]


def _metrics(marks, fee_bp, elapsed_days):
    # Work in units of the initial investment net of entry fees.
    peak = cost = 1 + Decimal(fee_bp) / 10000
    loss = Decimal(0)
    for value in marks:
        peak = max(peak, value)
        loss = max(loss, 1 - value / peak)
    terminal = marks[-1] / cost
    return terminal, loss, terminal ** (Decimal("365.25") / elapsed_days) - 1


def _delta(after, before):
    return dict(terminal_relative_bp=_signed_bp(Fraction(after[0] / before[0] - 1)),
                max_drawdown_change_bp=_signed_bp(Fraction(after[1] - before[1])),
                cagr_change_bp=_signed_bp(Fraction(after[2] - before[2])))


def _sensitivity(paths, rules, days, staged):
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
    sleeves = {}
    for index, feed in enumerate(("eodhd", "marilux")):
        corrected = {}
        for symbol, path in paths.items():
            prices, cash, splits = path[index], path[2], path[3]
            if list(prices) != days:
                raise ValueError("Misaligned study sessions")
            corrected[symbol] = _levels(prices, cash, splits)
        without = dict(paths["IEF"][2])
        del without[_EX]
        omitted = _levels(paths["IEF"][index], without, paths["IEF"][3])
        sleeves[feed] = corrected
        sleeves[feed + "_omitted"] = dict(corrected, IEF=omitted)
        for suffix, ledger in (("_staged", staged), ("_overlay", {**staged, _EX: paths["IEF"][2][_EX]})):
            levels = _levels(paths["IEF"][index], ledger, paths["IEF"][3])
            sleeves[feed + suffix] = dict(corrected, IEF=levels)

    mixes = {}
    for name, weights in rules["weights"].items():
        series = {key: _mix(panel, weights) for key, panel in sleeves.items()}
        mixes[name] = {}
        for fee in (rules["primary_fee_bp"], rules["sensitivity_fee_bp"]):
            measures = {k: _metrics(marks, fee, elapsed) for k, marks in series.items()}
            a, b = measures["eodhd"], measures["marilux"]
            mixes[name][fee] = dict(
                insert_cash_eodhd=_delta(a, measures["eodhd_omitted"]),
                insert_cash_marilux=_delta(b, measures["marilux_omitted"]),
                overlay_minus_staged_marilux=_delta(measures["marilux_overlay"], measures["marilux_staged"]),
                issuer_minus_overlay_marilux=_delta(b, measures["marilux_overlay"]),
                overlay_minus_staged_eodhd=_delta(measures["eodhd_overlay"], measures["eodhd_staged"]),
                issuer_minus_overlay_eodhd=_delta(a, measures["eodhd_overlay"]),
                marilux_minus_eodhd_with_issuer_cash=_delta(b, a),
                arbitrary_quote_bounds=hold_bounds(paths, weights, fee_bp=fee))
    return mixes


def investigate(home, reference, paired_inventory, inventory, events):
    actions = treasury_actions(home, reference, events)
    root = home / "history"
    manifest = json.loads(_blob(root / "snapshots", reference))
    panels = json.loads(_blob(root / "objects", manifest["normalized_sha256"]))
    start, end = date.fromisoformat(FIRST), date.fromisoformat(LAST)
    _, days = _window(SYMBOLS, start, end, manifest["through"])
    paired = _pair(home, paired_inventory, manifest, days)
    _, _, staged, _ = _replay(home, inventory, manifest)
    kind, key, ledgers = _read_evidence(events, manifest)
    if (kind != "issuer" or actions["issuer_sha256"] != key
            or (actions["start"], actions["through"]) != (start, end)):
        raise ValueError("Issuer evidence or study window changed during action review")

    ledger = ledgers["IEF"]["dividends"]
    inputs = dict(eodhd_snapshot=reference, paired_inventory=paired_inventory,
                  inventory=inventory, issuer=key, ief_ledger=ledger.sha256,
                  action_review_sha256=digest(json_bytes(actions)))
    paths = {}
    for symbol in SYMBOLS:
        cash = {d: Fraction(v) for d, v in ledgers[symbol]["dividends"].rows.items() if FIRST < d <= LAST}
        splits = {r["date"]: Fraction(r["ratio"]) for r in panels[symbol]["splits"]}
        paths[symbol] = _closes(panels[symbol]["bars"]), _closes(paired[symbol]), cash, splits
    left, right, issuer, splits = paths["IEF"]
    observed = {d: Fraction(v) for d, v in staged["IEF"].items() if FIRST < d <= LAST}
    proposal = _proposal(inputs, issuer, observed, actions["funds"]["IEF"]["events"][_EX],
                         _adjustments(paired["IEF"], issuer, splits))
    previous = days[days.index(_EX) - 1]
    event = {}
    for feed, prices in (("eodhd", left), ("marilux", right)):
        prior, close = prices[previous], prices[_EX]
        event[feed] = dict(prior=decimal_text(prior), close=decimal_text(close),
                           omitted_return_bp=_signed_bp(close / prior - 1),
                           issuer_return_bp=_signed_bp((close + issuer[_EX]) / prior - 1))
    rules = protocol()
    with localcontext(Context(prec=60)):
        sensitivities = _sensitivity(paths, rules, days, observed)
    return dict(schema=1, status="DIAGNOSTIC_ONLY", research_authorized=False,
                corrections_applied=False, venue_verified=False, paired_inventory_status="UNQUALIFIED",
                proposal=proposal, proposal_sha256=digest(json_bytes(proposal)),
                protocol_sha256=digest(json_bytes(rules)), capture_issues=actions["capture_issues"],
                split_basis=actions["split_basis"], start=FIRST, through=LAST, sessions=len(days),
                assumptions="Issuer ex-date reinvestment, provider splits, buy and hold, entry fees in bp",
                event=event, sensitivities=sensitivities)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".quantlab")
    parser.add_argument("--reference", required=True)
    parser.add_argument("--paired-inventory", required=True)
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--events", type=Path, required=True)
    sys.stdout.buffer.write(json_bytes(investigate(**vars(parser.parse_args()))))
    sys.exit(2)
