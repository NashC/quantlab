"""Replay saved targets at later closes without updating the signals."""
from datetime import date
from decimal import Context, Decimal as D, localcontext
from html import escape
from itertools import product

from quantlab import momentum_verify, research_engine, rotation_dates, rotation_report, rotation_rules
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


def _shift(days, schedule, lag):
    require(type(lag) is int and 0 <= lag < len(days) and days == sorted(set(days))
            and schedule.keys() <= set(days), "Invalid delay schedule")
    shifted = {days[i+lag]:schedule[d] for i,d in enumerate(days[:-lag] if lag else days)
               if d in schedule}
    require(days[lag] in shifted, "Missing initial delay target")
    return shifted


def analyze(panel, spec, result):
    """Caller replays the saved result first. All accounts share the same delay."""
    cases = _replay(panel, spec, result, cross=False)
    return dict(cases=cases, through=result["days"][-1], fee_bp=spec["fee_bp"], research_authorized=False)


def _replay(panel, spec, result, *, cross):
    spec = rotation_rules.validate(spec)
    dates = rotation_dates.sessions(spec)
    first = dates.index(rotation_dates.entry(spec))
    days = dates[first:]
    require(result["days"] == days and result["policy"]["spec"] == spec, "Different delay scope")
    schedules = rotation_rules.build(panel, spec)
    require(result["orders"] == {d:{s:str(w) for s,w in o.items()}
                                 for d,o in schedules["strategy"].items()}, "Different delay orders")
    names = tuple(sorted(panel))
    _, bars = research_engine._inputs(panel, names)
    baseline = spec["fee_bp"]
    # Verify the original zero-delay accounts first. Skip repeated fee levels.
    levels = list(dict.fromkeys([baseline, 0, 25])) if cross else [baseline]
    cases = []
    with localcontext(Context(prec=90)):
        growth = {s:[D(v.numerator)/v.denominator for v in momentum_verify._reconstruct(panel[s], dates, s)]
                  for s in names}
        timeline = [(i, dates[i], bars[i][0].close_utc.isoformat()) for i in range(first,len(dates))]
        for bp, lag in product(levels, (0,1,3)):
            fee = D(bp)
            for key, schedule in schedules.items():
                targets = _shift(days, schedule, lag)
                fills = {date.fromisoformat(d):ordered_weights(w)[1] for d,w in targets.items()}
                with localcontext(Context(prec=50)):
                    marks, _ = _account_marks(bars[first+lag:], names, fills[min(fills)],
                                              Rebalance.BUY_AND_HOLD, D(10000), fee, fill_targets=fills)
                    rows = [research_engine._entry(m, fee/10000, D(0)) for m in marks]
                momentum_verify._check(rows, key, fee/10000, targets, panel, growth, timeline[lag:])
                saved = result["accounts"][key]
                if not lag and bp == baseline:
                    require(digest(json_bytes(rows)) == saved["summary"]["ledger_sha256"]
                            and [r["wealth_usd"] for r in rows] == saved["wealth"],
                            "Delay baseline mismatch")
                final = rows[-1]["wealth_usd"]
                cases.append(dict(account=key, lag=lag, first=min(targets), last=max(targets),
                                  expired=len(schedule)-len(targets), ending_usd=final,
                                  delta_usd=str(D(final)-D(saved["wealth"][-1])),
                                  max_loss=str(max(D(r["drawdown"]) for r in rows)),
                                  fees_usd=str(sum(D(r["cost_usd"]) for r in rows))))
                if cross:
                    cases[-1]["fee_bp"] = bp
    return cases


def combined(panel, spec, result):
    """Cross execution delays and trading fees for each replayed account."""
    labels = dict(rotation_report.LABELS, strategy="Strategy")
    cases = _replay(panel, spec, result, cross=True)
    rows = []
    for c in sorted(cases, key=lambda x: (x["fee_bp"], x["lag"])):
        saved = c["fee_bp"] == spec["fee_bp"] and not c["lag"]
        rows.append((labels[c["account"]], c["fee_bp"], c["lag"], c["first"], c["expired"],
                     f'${D(c["ending_usd"]):,.2f}', "Saved" if saved else f'{D(c["delta_usd"]):+,.2f}',
                     f'{D(c["max_loss"]):.2%}', f'${D(c["fees_usd"]):,.2f}'))
    table = _table("Combined trading sensitivity",
                   ["Account","Fee (bp)","Extra sessions","First fill","Expired",
                    "Net final","Δ USD vs saved","Max loss","Costs"], rows)
    return (f'<section><h2>Fees and delays together</h2><p>Through {escape(result["days"][-1])}. '
            f'Each account uses its saved {escape(str(spec["fee_bp"]))} bp result without extra delay '
            'as its baseline. Fees apply to purchases and sales. All accounts wait in zero-yield cash '
            'until entry and hold previous positions through each delayed fill. Frozen orders beyond '
            'the last session expire. Identical fee levels appear once.</p>'+table+'</section>')


def render(data):
    labels = dict(rotation_report.LABELS, strategy="Strategy")
    rows = [(labels[c["account"]], c["lag"], c["first"], c["last"], c["expired"],
             f'${D(c["ending_usd"]):,.2f}', f'{D(c["delta_usd"]):+,.2f}',
             f'{D(c["max_loss"]):.2%}', f'${D(c["fees_usd"]):,.2f}') for c in data["cases"]]
    table = _table("Execution delays", ["Account","Extra sessions","First fill","Last fill","Expired",
                                       "Net final","Δ USD vs saved","Max loss","Costs"], rows)
    return (f'<section><h2>Execution delays</h2><p>Through {escape(data["through"])} at '
            f'{escape(str(data["fee_bp"]))} bp per traded dollar. All accounts wait in zero-yield cash '
            'until entry. Later fills keep the previous holdings through the delayed close. Targets '
            'stay frozen. Orders beyond the last session expire.</p>'+table+'</section>')
