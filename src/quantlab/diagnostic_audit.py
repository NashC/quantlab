"""Cross-check P23 using daily net returns, traded dollars and P22 summaries."""

from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab.diagnostic_concentration import LOG_TIE
from quantlab.historian import require
from quantlab.strategy_audit import _same


def _decline(path, rows, summary, episode):
    # Locate the first deepest loss using the account's saved drawdown marks.
    trough = max(range(len(rows)), key=lambda i: D(rows[i]["drawdown"]))
    _same(rows[trough]["drawdown"], D(summary["max_drawdown"]), "P22 maximum loss")
    peak = next((i for i in range(trough, -1, -1) if not D(rows[i]["drawdown"])), None)
    recovered = next((r["date"] for r in rows[trough+1:] if not D(r["drawdown"])), None)
    start = rows[peak]["date"] if peak is not None else "initial_cash"
    require((episode["path"], episode["peak"], episode["trough"], episode["recovery"])
            == (path, start, rows[trough]["date"], recovered), "Incorrect matched drawdown dates")
    return 0 if peak is None else peak + 1, trough + 1


def verify(pair, accounts, ledgers, slip):
    """Audit the original and revised receipts without altering their numerical contents."""
    with localcontext(Context(prec=75)):
        names = ("baseline", "ewma")
        a, b = (ledgers[k, slip] for k in names)
        old, new = (accounts[k, slip] for k in names)
        attribution, concentration = pair["attribution"], pair["concentration"]
        average = D(new["summary"]["mean_spy_weight"]) - D(old["summary"]["mean_spy_weight"])
        _same(attribution["mean_spy_weight_gap"], average, "mean exposure gap")

        # Accumulate component dollars forward in time, independently of
        # the production link based on terminal wealth and closing capital.
        monthly = {}
        exposure = costs = D(0)
        rate = D(5 + int(slip)) / 10000
        for i, (left, right) in enumerate(zip(a, b, strict=True)):
            month = left["date"][:7]
            factor = 1 + D(left["net_return"])
            monthly[month] = monthly.get(month, D(1)) * (1 + D(right["net_return"])) / factor
            old_capital = D(a[i-1]["wealth_usd"]) if i else D(10000)
            new_capital = D(b[i-1]["wealth_usd"]) if i else D(10000)
            exposure *= factor
            if i:
                def change(symbol):
                    return D(left["sleeves"][symbol]["total_index"]) / D(a[i-1]["sleeves"][symbol]["total_index"])
                exposure += average * new_capital * (change("SPY") - change("BIL"))
            costs = costs * factor + rate * (D(left["traded_usd"]) * new_capital / old_capital - D(right["traded_usd"]))
        total = attribution["total"]
        _same(total["exposure_usd"], exposure, "exposure attribution")
        _same(total["fees_usd"], costs, "trading cost attribution")
        gap = D(new["summary"]["ending_wealth_usd"]) - D(old["summary"]["ending_wealth_usd"])
        _same(total["timing_usd"], gap - exposure - costs, "timing attribution")

        prior = D(1)
        for year, left, right in zip(attribution["years"], old["folds"], new["folds"], strict=True):
            require(year["year"] == left["start"][:4] == right["start"][:4], "Wrong attribution year")
            ratio = (1 + D(right["total_return"])) / (1 + D(left["total_return"]))
            _same(prod(v for m, v in monthly.items() if m.startswith(year["year"])), ratio, "calendar year growth")
            _same(year["difference_usd"], D(a[-1]["wealth_usd"]) * prior * (ratio - 1), "year contribution")
            prior *= ratio
        for row in concentration["months"]:
            _same(D(row["log_relative"]).exp(), monthly[row["month"]], "monthly growth")
        if "tied_months" in concentration:
            low, high = (-LOG_TIE).exp(), LOG_TIE.exp()
            require(concentration["tied_months"] == sum(low <= x <= high for x in monthly.values())
                    and concentration["positive_months"] == sum(x > high for x in monthly.values()),
                    "Inconsistent monthly outcome counts")
        # Check omissions against the net return stream rather than month-end balances.
        ranked = sorted(monthly.values(), reverse=True)
        for key, count in (("without_top1", 1), ("without_top3", 3)):
            _same(concentration[key], prod(ranked[min(count, concentration["positive_months"]):]) - 1,
                  "omitted positive months")
        _same(concentration["without_2020"], prod(v for m, v in monthly.items() if m[:4] != "2020") - 1,
              "omitted 2020")
        for name, episode in zip(names, concentration["drawdowns"], strict=True):
            start, stop = _decline(name, ledgers[name, slip], accounts[name, slip]["summary"], episode)
            for k in names:
                growth = prod(1 + D(v["net_return"]) for v in ledgers[k, slip][start:stop])
                _same(episode[k + "_return"], growth - 1, "matched drawdown return")
