"""Independent P43 checks using holdings carried between resets and exact gap arithmetic."""

from decimal import Decimal as D, localcontext
from fractions import Fraction as F

from quantlab.general_gaps import FULL, WINDOWS
from quantlab.historian import require
from quantlab.mix_audit import check


def trades(panel, schedule, selected, fee, result):
    """Solve post-charge capital by fixed-point iteration using only the selected closes."""
    index = {r["date"]:i for i,r in enumerate(panel["BIL"])}
    amounts = dict.fromkeys(panel, D(0))
    sizes = []
    with localcontext(prec=75):
        units = dict.fromkeys(panel, D(0))
        for i,day in enumerate(sorted(selected)):
            prices = {k:D(v[index[day]]["total_index"]) for k,v in panel.items()}
            old = {k:units[k]*prices[k] for k in panel}
            gross = sum(old.values()) if i else D(10000)
            net = gross
            for _ in range(24):
                volume = {k:abs(net*schedule[day][k]-old[k]) for k in panel}
                after = gross - sum(volume.values())*fee/10000
                if abs(after-net) < D("1e-45"):
                    break
                net = after
            else:
                raise ValueError("Unresolved fee balance")
            units = {k:net*schedule[day][k]/prices[k] for k in panel}
            if day >= "2011":
                for k,v in volume.items():
                    amounts[k] += v
                    if v >= D("1e-30"):
                        sizes.append(v)
        for k,v in amounts.items():
            check(result["by_symbol"][k],v)
        check(result["max_ticket"],max(sizes, default=0))
        check(result["traded"],sum(amounts.values()))
        require(result["tickets"] == len(sizes), "Changed ticket count")


def gaps(accounts, comparisons):
    def value(name, fee, period=FULL, metric="cagr"):
        return F(accounts[name][fee]["periods"][period][metric])
    for fee, controls in comparisons.items():
        for name, row in controls.items():
            gross = value("selective","0") - value(name,"0")
            net = value("selective",fee) - value(name,fee)
            require(F(row["gross"]) == gross and F(row["growth"]) == net
                    and F(row["cost_effect"]) == net-gross
                    and F(row["relief"]) == value(name,fee,FULL,"max_drawdown")-value("selective",fee,FULL,"max_drawdown")
                    and row["growth_wins"] == sum(value("selective",fee,w)>value(name,fee,w) for w in WINDOWS)
                    and row["loss_wins"] == sum(value("selective",fee,w,"max_drawdown")<value(name,fee,w,"max_drawdown")
                                               for w in WINDOWS), "Changed cost attribution")
