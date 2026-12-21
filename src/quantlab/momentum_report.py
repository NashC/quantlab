"""P56 · Net performance of a fixed monthly rule and two passive controls."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path
import re

from quantlab import strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require

SYMBOLS = ("SPY", "QQQ", "GLD", "EFA")
LABELS = {"strategy":"Momentum", "benchmark":"Hold", "monthly":"Monthly"}
YEARS = tuple(str(y) for y in range(2017, 2026))
FEES = ("5", "15")


def _account(symbol, rows, days):
    require([r["date"] for r in rows] == days, "Invalid P56 ledger calendar")
    initial = peak = previous = D(10000)
    risk = cost = turnover = loss = D(0)
    years = {}
    for i, row in enumerate(rows):
        wealth = D(row["wealth_usd"])
        fee = D(row["cost_usd"])
        traded = D(row["turnover"])
        weight = D(row["sleeves"][symbol]["weight"])
        require(all(x.is_finite() for x in (wealth, fee, traded, weight))
                and wealth > 0 and 0 <= weight <= 1 and fee >= 0 and traded >= 0,
                "Invalid P56 ledger value")
        peak = max(peak, wealth)
        loss = max(loss, 1 - wealth / peak)
        cost += fee
        turnover += traded
        # A closing weight earns the next interval's return. Exclude the final mark.
        if i < len(rows)-1:
            risk += weight
        year = row["date"][:4]
        if year not in years:
            base = previous
        years[year] = str(wealth / base - 1)
        previous = wealth
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
    return dict(ledger_sha256=digest(json_bytes(rows)), ending_wealth_usd=str(wealth),
                total_return=str(wealth / initial - 1), cagr=str((wealth / initial)**(D("365.25")/elapsed)-1),
                max_drawdown=str(loss), mean_weight=str(risk / (len(rows)-1)),
                turnover=str(turnover), cost_usd=str(cost), years=years)


def summarize(symbol, accounts):
    days = [day for day in strategy_walk.sessions() if day >= "2017"]
    require(symbol in SYMBOLS and accounts.keys() == set(FEES)
            and all(group.keys() == LABELS.keys() for group in accounts.values()),
            "Incomplete P56 accounts")
    with localcontext(Context(prec=50)):
        return {fee:{k:_account(symbol, group[k], days) for k in LABELS}
                for fee, group in accounts.items()}


def render(packet):
    result = packet["result"]
    groups, targets, policy = result["groups"], result["targets"], result["policy"]
    require(packet["schema"] == 1 and packet["research_authorized"] is policy["research_authorized"] is False
            and policy["retrospective"] is True and groups.keys() == targets.keys() == set(SYMBOLS),
            "Unexpected P56 report")
    fills = {item["fill_date"] for item in strategy_walk.schedule(strategy_walk.sessions(), "momentum")}
    totals, years, diffs = [], [], []
    for symbol in SYMBOLS:
        cases = groups[symbol]
        require(cases.keys() == set(FEES) and targets[symbol].keys() == fills
                and all(D(x) in (D(0), D(".8")) for x in targets[symbol].values()),
                "Changed momentum grid")
        for fee in FEES:
            accounts = cases[fee]
            require(accounts.keys() == LABELS.keys(), "Missing P56 control")
            strategy = accounts["strategy"]
            for key, name in LABELS.items():
                row = accounts[key]
                compound = D(1)
                require(row["years"].keys() == set(YEARS)
                        and re.fullmatch("[0-9a-f]{64}",row["ledger_sha256"]), "Invalid annual evidence")
                with localcontext(Context(prec=65)):
                    for year in YEARS:
                        value = D(row["years"][year])
                        require(value.is_finite() and value > -1, "Invalid annual return")
                        compound *= 1 + value
                    require(all(D(row[k]).is_finite() and 0 <= D(row[k]) <= 1
                                for k in ("mean_weight", "max_drawdown"))
                            and all(D(row[k]).is_finite() and D(row[k]) >= 0 for k in ("turnover", "cost_usd"))
                            and D(row["cagr"]).is_finite(), "Invalid momentum metrics")
                    require(abs(compound-1-D(row["total_return"])) < D("1e-40")
                            and abs(compound*10000-D(row["ending_wealth_usd"])) < D("1e-36"),
                            "Annual returns do not reconcile")
                totals.append((symbol,fee,name,f'{D(row["cagr"]):.2%}',f'{D(row["max_drawdown"]):.2%}',
                               f'{D(row["mean_weight"]):.2%}',f'{D(row["turnover"]):.2f}',
                               f'{D(row["cost_usd"]):,.2f}'))
                if key != "strategy":
                    wins = sum(D(strategy["years"][y]) > D(row["years"][y]) for y in YEARS)
                    diffs.append((symbol,fee,name,
                                  f'{100*(D(strategy["cagr"])-D(row["cagr"])):+.3f}',
                                  f'{100*(D(strategy["max_drawdown"])-D(row["max_drawdown"])):+.3f}',
                                  f"{wins} / 9"))
            for y in YEARS:
                years.append((symbol,fee,y,*(f'{D(accounts[k]["years"][y]):.2%}' for k in LABELS)))
    gaps = _table("Differences", ["ETF","Fee bp","Control","Growth pp","Drawdown pp","Years ahead"], diffs)
    levels = _table("Accounts", ["ETF","Fee bp","Rule","CAGR","Max loss","Mean ETF weight",
                                 "Turnover ×","Cost USD"], totals)
    annual = _table("Years", ["ETF","Fee bp","Year",*LABELS.values()], years)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Momentum across ETFs · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Momentum</span><small>Exploratory</small></header>
    <main><div class="period">2017–2025<span>Four ETFs</span></div>
    <h1>Did the same momentum rule help across ETFs?</h1>
    <p>Each portfolio pairs one ETF with BIL. A positive 252-session total return at month end
    sets an 80% ETF target for the next close. Otherwise momentum holds only BIL.
    Hold starts at 80% and drifts. Monthly resets to 80% every month.</p>
    <h2>Momentum minus control</h2>
    <p>Positive growth means higher annualized return. Positive drawdown means deeper losses.
    Gaps use percentage points. Years ahead counts strictly higher annual returns.</p>{gaps}
    <h2>Net portfolio results</h2>
    <p>Each account begins with $10,000. Costs apply to each dollar traded including entry.
    Exposure averages actual weights held between closes. Turnover sums traded fractions.</p>{levels}
    <h2>Calendar returns</h2>
    <p>Positions carry across years. The first year includes entry fees. These overlapping,
    previously examined histories provide retrospective evidence only.</p>{annual}
    {''.join('<p>' + escape(item) + '</p>' for item in result.get("warnings", []))}
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
