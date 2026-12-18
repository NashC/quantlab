# P27 · What did diversification change?

P26 showed why a whole-period drawdown can hide changes after an early shock. P27 tests broader holdings and two sizing rules on the same 2020–2025 dates. These dates were already seen. The exercise grants no approval for trading or prospective validation.

## Workstreams

| Workstream | Design |
|---|---|
| P27.1 · Screen the archive | Use the fixed list below and one checked dataset with its quality snapshot. Reject an incomplete universe. Preserve warnings and the exact checkpoint before calculating any portfolio results. |
| P27.2 · Simulate portfolios | Start five independent accounts at $10,000 on the first 2020 close. Check all daily balances, fills and fees against raw closes, cash distributions and splits. |
| P27.3 · Construct weights | Estimate each monthly target using only 252 completed daily returns through the previous close. Compare equal weight, inverse volatility and equal risk contribution. |
| P27.4 · Assess robustness | Reconcile every overlapping 252-session return and three fixed stress windows, plus full drawdown and recovery dates, at 5 and 15 bp per dollar traded. |
| P27.5 · Compare and replay | Inspect rolling returns, monthly targets, estimated variance shares and all ten accounts in the offline dashboard. Reproduce the complete result from the frozen plan and bundle. |

## Scope

The screen covers twelve prespecified US-listed ETFs. They span US large and small stocks (SPY, IWM), developed and emerging international stocks (EFA, EEM), US real estate (VNQ), aggregate, long Treasury, inflation-linked and corporate bonds (AGG, TLT, TIP, LQD), gold and commodities (GLD, DBC) and Treasury bills (BIL). The historical calendar runs from December 31, 2015 through December 31, 2025. The screener checks the full calendar including warm-up. A missing history stops acquisition of the joint pin. A failed instrument check blocks scoring without dropping the fund.

The list was chosen for coverage of different exposures. It is a sample of surviving funds with overlapping holdings. Each ETF is a separate allocation. Multiple stock or bond funds may share underlying risks. The study uses retrospective single-provider histories and excludes taxes, financing, forced terminal sales and market impact beyond the specified trading costs.

## Read the comparisons

1. Compare monthly 80% SPY and 20% BIL against holding that starting portfolio without trading. This measures the effect of monthly resets.
2. Compare equal weight against monthly 80/20. Both keep the same 20% BIL target. The change in the other 80% includes both diversification and a different mix of risks.
3. Compare inverse volatility and risk parity against equal weight. These portfolios share all holdings, fees and closing schedules. This measures the incremental effect of sizing.

On the first trading close of each month, old holdings earn that day’s return before the new order executes. Entry and all purchases and sales incur the specified rate. The high-cost case adds ten basis points to the five basis point fee. Inverse volatility uses reciprocal sample standard deviations. Risk parity equalizes forecast contributions to variance in the non-reserve sleeve using the sample covariance matrix with 20% shrinkage toward its diagonal. The solver uses positive weights without leverage. Displayed risk shares exclude BIL and reflect the estimate at the time of the decision.

Report stress returns and peak-to-trough losses for January–March 2020, calendar 2022 and April–June 2025. Each interval starts from the preceding close or original cash and resets its drawdown peak. The 252-session chart uses the same starting convention. Overlapping observations do not supply independent trials. The full-period drawdown can span calendar boundaries. Recovery means regaining the earlier peak. The controls and cost cases remain visible irrespective of outcomes.

## Independent audit

Before scoring, reconstruct the allocation windows from raw closes, distributions and splits. A separate covariance calculation checks target weights and fitted variance shares. A second daily calculation rolls net growth forward one observation at a time and checks stress dates, drawdowns and the worst window. The dashboard compares the selected pair at each cost and counts higher rolling returns, treating differences up to 10⁻¹² as ties for display.

## Reproduce privately

Use a clean checkout. The default freeze uses the local warehouse and its quality snapshot. To reuse a pinned export, add `--bundle-sha256 "$BUNDLE"` to freeze. Pass the same `--out PATH` to all commands for a custom library.

```sh
umask 077
multi() { uv run --offline --locked python -IB -m quantlab explore multi "$@"; }
multi freeze
# Set PLAN to the printed plan digest
multi run --sha256 "$PLAN"
# Set RESULT to the printed result digest
multi replay --sha256 "$RESULT"
```

Keep the private plan and result in `multi` and the three bundle files in `pins`. A new run requires the clean freeze revision. Replay rechecks the original history and recomputes all 72 decisions and ten ledger hashes before rewriting the report. The HTML includes its own data and viewer and can be opened offline. Local replay alone cannot establish encrypted recovery.

## Verify encrypted recovery

Use the result and report SHA-256 values retained at run time after the encrypted research snapshot has captured both receipts, the page and the full pin. Use a new proof path outside Git and the research library.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --multi --sha256 "$RESULT" --saved-report-sha256 "$REPORT" \
  --out "$WORK/multi-restore.json"
```

Verify the archived and regenerated report hashes at the same presentation revision. P27 restores its own pin independently of P18. The five input files exclude the separately checked HTML.
