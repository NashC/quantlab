"""Canonical output artifacts and a readable exploratory comparison."""

import csv
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, localcontext
from io import StringIO

from quantlab.codec import json_bytes
from quantlab.contracts import (
    DataKind, DecisionSession, EvaluationResult, EvaluationSettings, LedgerRow, Portfolio, ValidatedDataset,
)


def outputs(
    result: EvaluationResult, dataset: ValidatedDataset, schedule: Sequence[DecisionSession],
    settings: EvaluationSettings, fixture_targets: dict[date, str] | None,
) -> dict[str, bytes]:
    identity = {
        "data_kind": result.data_kind, "stage": result.stage, "snapshot_sha256": result.snapshot_sha256,
    }
    computed = {decision.schedule.fill_session: decision for decision in result.decisions}
    targets = fixture_targets if fixture_targets is not None else {
        day: decision.target_symbol for day, decision in computed.items()
    }
    bars = {(bar.session, bar.symbol): bar for bar in dataset.bars}
    schedule_by_fill = {decision.fill_session: decision for decision in schedule}
    ledger = StringIO(newline="")
    writer = csv.writer(ledger, lineterminator="\n")
    writer.writerow([
        "data_kind", "stage", "snapshot_sha256", "portfolio", "session", "mark_utc",
        "signal_session", "modeled_cutoff_utc", "target", "signal_adjusted_close", "trailing_mean",
        "spy_weight_for_interval", "bil_weight_for_interval", "spy_weight_after_close", "bil_weight_after_close",
        "spy_raw_fill", "bil_raw_fill", "spy_traded_usd", "bil_traded_usd", "gross_interval_return",
        "wealth_before_fees_usd", "wealth_after_fees_usd",
        "traded_usd", "fees_usd", "turnover", "drawdown", "source_rows",
    ])
    by_portfolio = defaultdict(list)
    running_peaks = defaultdict(lambda: settings.starting_cash_usd)
    with localcontext(prec=50):
        for row in result.ledger:
            day = row.session
            by_portfolio[row.portfolio].append(row)
            decision = schedule_by_fill.get(day) if row.portfolio is Portfolio.TREND else None
            exposure_changed = row.traded_usd > 0
            spy, bil = (bars[day, symbol] for symbol in ("SPY", "BIL"))
            spy_traded = bil_traded = Decimal(0)
            if exposure_changed:
                if row.spy_weight_for_interval:
                    spy_traded = row.wealth_before_fees_usd
                if row.bil_weight_for_interval:
                    bil_traded = row.wealth_before_fees_usd
                spy_traded += row.spy_weight_after_close * row.wealth_after_fees_usd
                bil_traded += row.bil_weight_after_close * row.wealth_after_fees_usd
            running_peaks[row.portfolio] = max(running_peaks[row.portfolio], row.wealth_after_fees_usd)
            writer.writerow([
                *identity.values(), row.portfolio, day, spy.close_utc.isoformat(),
                decision.signal_session if decision else "", decision.cutoff_utc.isoformat() if decision else "",
                targets[day] if decision else "",
                computed[day].signal_adjusted_close if decision and day in computed else "",
                computed[day].trailing_mean if decision and day in computed else "",
                row.spy_weight_for_interval, row.bil_weight_for_interval, row.spy_weight_after_close,
                row.bil_weight_after_close,
                spy.raw_close if spy_traded else "", bil.raw_close if bil_traded else "",
                spy_traded, bil_traded, row.gross_interval_return, row.wealth_before_fees_usd, row.wealth_after_fees_usd,
                row.traded_usd, row.fees_usd, row.traded_usd / row.wealth_before_fees_usd,
                1 - row.wealth_after_fees_usd / running_peaks[row.portfolio],
                json_bytes(row.source_rows).decode().strip(),
            ])
        spy_closes = [bars[row.session, "SPY"].adjusted_close for row in by_portfolio[Portfolio.BUY_HOLD_SPY]]
        asset_returns = [current / prev - 1 for prev, current in zip(spy_closes, spy_closes[1:])]
        metrics = {
            **identity,
            "starting_cash_usd": settings.starting_cash_usd,
            "first_fill_session": settings.first_fill_session,
            "last_mark_session": settings.last_mark_session,
            "warnings": result.warnings,
            "trend_exit_cycles": _exit_cycles(by_portfolio[Portfolio.TREND]),
            "portfolios": [
                _metrics(summary, by_portfolio[summary.portfolio], asset_returns, settings.starting_cash_usd)
                for summary in result.summaries
            ],
            "trend_vs_controls": [
                {
                    "control": control.portfolio,
                    "max_drawdown_relief": control.max_drawdown - result.summaries[0].max_drawdown,
                    "cagr_cost": control.cagr - result.summaries[0].cagr if control.cagr is not None else None,
                }
                for control in result.summaries[1:]
            ],
        }
    decision_artifact = {
        **identity,
        "availability_basis": (
            "synthetic_fixture" if result.data_kind is DataKind.SYNTHETIC else "modeled_historical_cutoff"
        ),
        "target_basis": "scheduled_fixture_targets" if fixture_targets is not None else "trailing_mean",
        "decisions": result.decisions,
        "fixture_targets": fixture_targets and {day.isoformat(): target for day, target in fixture_targets.items()},
    }
    return {
        "ledger.csv": ledger.getvalue().encode(),
        "metrics.json": json_bytes(metrics),
        "decisions.json": json_bytes(decision_artifact),
        "schedule.json": json_bytes({**identity, "sessions": schedule}),
    }


def _exit_cycles(rows: Sequence[LedgerRow]) -> dict:
    completed = []
    exit_session = None
    for row in rows:
        if row.spy_weight_for_interval and row.bil_weight_after_close:
            exit_session = row.session
        elif exit_session is not None and row.spy_weight_after_close:
            completed.append({"exit_session": exit_session, "reentry_session": row.session})
            exit_session = None
    return {"completed_count": len(completed), "completed": completed, "open_exit_session": exit_session}


def _metrics(summary, rows: Sequence[LedgerRow], asset_returns: Sequence[Decimal], cash: Decimal) -> dict:
    zero = Decimal(0)
    net = [
        row.wealth_after_fees_usd / prev.wealth_after_fees_usd - 1 for prev, row in zip(rows, rows[1:])
    ]
    variance = covariance = market_variance = zero
    if len(net) >= 2:
        net_mean = sum(net) / len(net)
        market_mean = sum(asset_returns) / len(asset_returns)
        variance = sum((value - net_mean) ** 2 for value in net) / (len(net) - 1)
        market_variance = sum((value - market_mean) ** 2 for value in asset_returns) / (len(net) - 1)
        covariance = sum(
            (value - net_mean) * (market - market_mean) for value, market in zip(net, asset_returns, strict=True)
        ) / (len(net) - 1)
    gross_growth = Decimal(1)
    peak = cash
    open_drawdown = False
    recoveries = []
    for row in rows:
        gross_growth *= 1 + row.gross_interval_return
        wealth = row.wealth_after_fees_usd
        if wealth >= peak:
            if open_drawdown:
                recoveries.append(row.session)
            peak = wealth
            open_drawdown = False
        else:
            open_drawdown = True
    weights = [row.spy_weight_after_close for row in rows]
    return {
        "portfolio": summary.portfolio,
        "ending_wealth_usd": summary.ending_wealth_usd,
        "cagr": summary.cagr,
        "max_drawdown": summary.max_drawdown,
        "fees_usd": summary.fees_usd,
        "turnover": sum(row.traded_usd / row.wealth_before_fees_usd for row in rows),
        "gross_growth": gross_growth - 1,
        "net_growth": summary.ending_wealth_usd / cash - 1,
        "volatility_annualized": (variance * 252).sqrt() if len(net) >= 2 else None,
        "spy_beta": covariance / market_variance if market_variance else None,
        "average_earned_spy_weight": sum(row.spy_weight_for_interval for row in rows[1:]) / len(net) if net else None,
        "close_spy_weight_range": [min(weights), sum(weights) / len(weights), max(weights)],
        "recovery_sessions": recoveries,
        "drawdown_open_at_last_mark": open_drawdown,
    }


def render_report(result: EvaluationResult, settings: EvaluationSettings, run_id: str) -> bytes:
    heading = "Synthetic accounting check" if result.data_kind == "synthetic" else "Exploratory development comparison"
    if result.stage == "frozen_historical":
        heading = "Frozen historical comparison"
    replay = f"uv run --locked --offline python -m quantlab replay --run {run_id} --snapshot {result.snapshot_sha256}"
    lines = [
        f"# {heading}", "", f"Data kind **{result.data_kind}** · Stage **{result.stage}**",
        "", f"Run `{run_id}`", "", f"Snapshot `{result.snapshot_sha256}`", "",
        f"Scoring closes {settings.first_fill_session} through {settings.last_mark_session}.",
        "", "| Portfolio | Ending wealth | CAGR | Max drawdown | Fees |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in result.summaries:
        cagr = f"{row.cagr:.2%}" if row.cagr is not None else "—"
        lines.append(
            f"| {row.portfolio} | ${row.ending_wealth_usd:,.6f} | {cagr}"
            f" | {row.max_drawdown:.2%} | ${row.fees_usd:,.6f} |"
        )
    if result.data_kind == "market":
        lines += [
            "", "| Trend versus | Drawdown relief | CAGR cost |",
            "|---|---:|---:|",
        ]
        trend, *controls = result.summaries
        for control in controls:
            relief = (control.max_drawdown - trend.max_drawdown) * 100
            cost = (control.cagr - trend.cagr) * 100
            lines.append(f"| {control.portfolio} | {relief:+.2f} pp | {cost:+.2f} pp |")
    if result.warnings:
        lines += ["", "## Liquidity warnings", "", *(f"- {warning}" for warning in result.warnings)]
    if result.data_kind == "synthetic":
        lines += ["", "Invented prices and scheduled targets test the accounting. The short path makes CAGR illustrative."]
    else:
        lines += ["", "Historical availability is modeled. Adjusted closes proxy total returns and raw closes proxy fills."]
    lines += [
        "", "The ledger records earned and post-close weights. The decisions file records signal inputs and their source rows.",
        "", "## Replay from the recorded checkout", "", "```sh", replay, "```", "",
    ]
    return "\n".join(lines).encode()
